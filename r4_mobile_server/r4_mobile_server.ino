/* UNO R4 WiFi 手機頁面 + 近90分鐘RAM緩衝（每15秒1筆，共360筆）。
 * 使用者可直接燒錄此範例，或將WiFi/API部分合併到同學現有程式。
 * Arduino IDE板型：Arduino UNO R4 WiFi，勿選UNO R3。
 * 程式庫：DallasTemperature、OneWire（MPU-6500 / MPU-6050 使用內建 Wire 直接讀取）。
 * WiFiS3隨R4板套件提供。手機頁面由web_page.h供應，不使用外部網站。
 * 注意：這不是SD記錄；斷電清空RAM。內建LED是溫度/震動門檻警報，不是桌面AI。
 */
#include <WiFiS3.h>
#include <Wire.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <math.h>
#include "web_page.h"

// 1. 可修改WiFi帳密（密碼至少8字元）與硬體接線。
char SSID[]="ColdChain-R4";
char PASSWORD[]="123456789";
const uint8_t TEMP_PIN=2,GREEN_LED=6,YELLOW_LED=7,RED_LED=8;
const float TEMP_LIMIT=8.0,TEMP_CLEAR=7.5; // 展示值，依貨物保存需求修改
const float SHOCK_LIMIT=30.0,SHOCK_CLEAR=15.0; // m/s²，手機與板子需同步
const uint16_t CAPACITY=360; // 360 筆 × 15 秒 = 90 分鐘離線緩衝
const uint32_t PACKET_INTERVAL_MS=15000; // 每 15 秒打包 1 筆（震動仍維持 50Hz 持續偵測）
WiFiServer server(80);
OneWire oneWire(TEMP_PIN);
DallasTemperature probe(&oneWire);
uint8_t imuAddr=0;

bool imuWriteReg(uint8_t reg,uint8_t val){
 Wire.beginTransmission(imuAddr);Wire.write(reg);Wire.write(val);
 return Wire.endTransmission()==0;
}
bool initIMU(){
 uint8_t addrs[2]={0x68,0x69};
 for(uint8_t i=0;i<2;i++){
  Wire.beginTransmission(addrs[i]);Wire.write(0x75); // WHO_AM_I (MPU6050=0x68, MPU6500=0x70)
  if(Wire.endTransmission()!=0||Wire.requestFrom(addrs[i],(uint8_t)1)!=1)continue;
  uint8_t id=Wire.read();
  if(id==0x00||id==0xFF)continue;
  imuAddr=addrs[i];
  if(!imuWriteReg(0x6B,0x00))return false; // 喚醒晶片 (PWR_MGMT_1)
  delay(50);
  imuWriteReg(0x1C,0x10); // ±8g (ACCEL_CONFIG)
  imuWriteReg(0x1A,0x04); // DLPF ~20Hz (MPU6050)
  imuWriteReg(0x1D,0x04); // Accel DLPF ~20Hz (MPU6500)
  return true;
 }
 return false;
}
bool readAccel(float &x,float &y,float &z){
 if(!imuAddr)return false;
 Wire.beginTransmission(imuAddr);Wire.write(0x3B);
 if(Wire.endTransmission()!=0||Wire.requestFrom(imuAddr,(uint8_t)6)!=6)return false;
 int16_t rx=(int16_t)((Wire.read()<<8)|Wire.read());
 int16_t ry=(int16_t)((Wire.read()<<8)|Wire.read());
 int16_t rz=(int16_t)((Wire.read()<<8)|Wire.read());
 const float scale=9.80665f/4096.0f; // ±8g -> 4096 LSB/g
 x=rx*scale;y=ry*scale;z=rz*scale;
 return true;
}

// 2. 固定大小環形緩衝，不隨運送時間增加RAM用量。
struct Reading {uint32_t seq,uptime;float temp,peak;uint16_t events;uint8_t valid;};
Reading ringBuffer[CAPACITY];
uint16_t writeIndex=0,stored=0;
uint32_t sequence=0,bootTag=0,lastMotion=0,lastPacket=0,tempStart=0,lastShock=0;
float temperature=NAN,peak=0;
uint16_t eventCount=0;
bool mpuAvailable=false,motionOK=false,inShock=false,haveShock=false,tempAlarm=false,firstPacketSent=false;

// 3. 高頻感測和每秒彙整：在服務網頁時也盡可能持續呼叫。
void sensors(){
 uint32_t now=millis();
 if(now-tempStart>=750){
  float v=probe.getTempCByIndex(0);
  temperature=(v!=DEVICE_DISCONNECTED_C&&v>=-55&&v<=125)?v:NAN;
  probe.requestTemperatures();tempStart=millis();
 }
 if(mpuAvailable&&now-lastMotion>=20){
  lastMotion=now;float x,y,z;
  motionOK=readAccel(x,y,z);
  if(motionOK){
   float shock=fabs(sqrt(x*x+y*y+z*z)-9.80665);
   if(shock>peak)peak=shock;
   if(!inShock&&shock>=SHOCK_LIMIT){eventCount++;inShock=true;lastShock=now;haveShock=true;}
   if(inShock&&shock<SHOCK_CLEAR)inShock=false;
  }
 }
 bool firstReady=!firstPacketSent&&!isnan(temperature)&&mpuAvailable&&motionOK;
 if(firstReady||now-lastPacket>=PACKET_INTERVAL_MS){
  lastPacket=now;firstPacketSent=true;
  bool ok=!isnan(temperature)&&mpuAvailable&&motionOK;
  Reading r={++sequence,now,temperature,peak,eventCount,(uint8_t)ok};
  ringBuffer[writeIndex]=r;writeIndex=(writeIndex+1)%CAPACITY;if(stored<CAPACITY)stored++;
  peak=0;eventCount=0;
 }
 if(!isnan(temperature)){
  if(temperature>=TEMP_LIMIT)tempAlarm=true;else if(temperature<=TEMP_CLEAR)tempAlarm=false;
 }
 bool fault=isnan(temperature)||!mpuAvailable||!motionOK;
 bool shake=haveShock&&now-lastShock<2000;
 digitalWrite(RED_LED,fault?((now/300)%2):tempAlarm);
 digitalWrite(YELLOW_LED,!fault&&!tempAlarm&&shake);
 digitalWrite(GREEN_LED,!fault&&!tempAlarm&&!shake);
}

void headers(WiFiClient &client,const char* type,int code=200){
 client.print(code==200?"HTTP/1.1 200 OK\r\n":"HTTP/1.1 400 Bad Request\r\n");
 client.print("Content-Type: ");client.println(type);
 client.println("Cache-Control: no-store");client.println("Connection: close");client.println();
}
void sendPage(WiFiClient &client){
 headers(client,"text/html; charset=utf-8");
 const size_t length=sizeof(WEB_PAGE)-1;
 for(size_t i=0;i<length&&client.connected();i+=512){
  sensors();size_t n=(length-i<512)?length-i:512;
  if(client.write((const uint8_t*)WEB_PAGE+i,n)!=n)break;
 }
}
// API回傳一批尚未接收的資料，手機用seq去重，boot_id辨識重新開機。
void sendSamples(WiFiClient &client,uint32_t after){
 headers(client,"application/json; charset=utf-8");
 uint32_t latest=sequence;
 uint16_t first=(writeIndex+CAPACITY-stored)%CAPACITY;
 uint32_t oldest=stored?ringBuffer[first].seq:0;
 client.print("{\"boot_id\":\"");client.print(bootTag,HEX);
 client.print("\",\"oldest_seq\":");client.print(oldest);
 client.print(",\"latest_seq\":");client.print(latest);
 client.print(",\"shock_limit_ms2\":");client.print(SHOCK_LIMIT,1);
 client.print(",\"sample_interval_ms\":");client.print(PACKET_INTERVAL_MS);
 client.print(",\"samples\":[");
 bool comma=false;uint16_t sent=0;
 // 本次最多60筆，避免一次HTTP佔用太久。後續請求會繼續接。
 for(uint16_t i=0;i<stored&&sent<60;i++){
  Reading r=ringBuffer[(first+i)%CAPACITY];if(r.seq<=after)continue;
  char row[220];
  if(r.valid){
   snprintf(row,sizeof(row),"%s{\"seq\":%lu,\"uptime_ms\":%lu,\"temp_c\":%.3f,\"shock_peak_ms2\":%.3f,\"shock_count\":%u,\"sensor_ok\":true}",comma?",":"",(unsigned long)r.seq,(unsigned long)r.uptime,r.temp,r.peak,r.events);
  }else{
   snprintf(row,sizeof(row),"%s{\"seq\":%lu,\"uptime_ms\":%lu,\"temp_c\":null,\"shock_peak_ms2\":null,\"shock_count\":%u,\"sensor_ok\":false}",comma?",":"",(unsigned long)r.seq,(unsigned long)r.uptime,r.events);
  }
  comma=true;sent++;client.print(row);
 }
 client.print("]}");
}
void serve(){
 WiFiClient client=server.available();if(!client)return;
 char request[200];size_t used=0;bool gotLine=false;
 uint32_t start=millis();
 while(client.connected()&&millis()-start<1200&&!gotLine){
  sensors();
  if(client.available()){
   char c=client.read();if(c=='\n')gotLine=true;
   else if(c!='\r'&&used<sizeof(request)-1)request[used++]=c;
  }
 }
 request[used]='\0';
 // 讀掉HTTP標頭，只記最後四個字元，不把整串標頭存進RAM。
 uint32_t tail=0;size_t headerBytes=0;
 while(gotLine&&client.connected()&&millis()-start<1800&&headerBytes<4096){
  sensors();if(client.available()){tail=(tail<<8)|(uint8_t)client.read();headerBytes++;if(tail==0x0d0a0d0a||tail==0x00000d0a)break;}
 }
 if(strncmp(request,"GET /api/samples",16)==0){
  char* q=strstr(request,"after=");uint32_t after=q?strtoul(q+6,NULL,10):0;sendSamples(client,after);
 }else if(strncmp(request,"GET / ",6)==0||strncmp(request,"GET /index.html ",16)==0){sendPage(client);}
 else{headers(client,"text/plain",400);client.print("Use / or /api/samples?after=0");}
 client.stop();
}
void printSensorStatus(){
 int tempCount=probe.getDeviceCount();
 Serial.print("[DS18B20] ");
 if(tempCount>0&&!isnan(temperature)){Serial.print("OK (");Serial.print(temperature,2);Serial.println(" C)");}
 else if(tempCount>0){Serial.println("OK (偵測到探頭，等待首筆讀數)");}
 else{Serial.println("FAIL (未偵測到，請檢查 D2 與 4.7k 上拉電阻)");}
 Serial.print("[IMU] ");
 if(mpuAvailable){Serial.print("OK (addr=0x");Serial.print(imuAddr,HEX);Serial.println(")");}
 else{Serial.println("FAIL (未偵測到，請檢查 A4/A5 與供電)");}
}
void setup(){
 Serial.begin(115200); // 最多等 1.5 秒給電腦序列埠，接行動電源不卡住。
 uint32_t sWait=millis();while(!Serial&&millis()-sWait<1500){}
 pinMode(GREEN_LED,OUTPUT);pinMode(YELLOW_LED,OUTPUT);pinMode(RED_LED,OUTPUT);
 Wire.begin();mpuAvailable=initIMU();
 probe.begin();probe.setResolution(12);probe.setWaitForConversion(false);probe.requestTemperatures();tempStart=millis();
 Serial.println("=== 開機感測器檢查 ===");
 printSensorStatus();
 randomSeed(analogRead(A0)^micros());bootTag=((uint32_t)random(1,0x7fffffff))^micros();
 if(WiFi.status()==WL_NO_MODULE){Serial.println("ERROR: WiFi module not found");while(true){digitalWrite(RED_LED,HIGH);delay(300);digitalWrite(RED_LED,LOW);delay(300);}}
 WiFi.config(IPAddress(192,168,4,1));
 if(WiFi.beginAP(SSID,PASSWORD)!=WL_AP_LISTENING){Serial.println("ERROR: AP start failed");while(true){sensors();}}
 uint32_t apStart=millis();while(millis()-apStart<5000){sensors();}
 server.begin();
 Serial.println("=== 系統就緒 ===");
 printSensorStatus();
 Serial.print("WiFi: ");Serial.println(SSID);Serial.print("Open http://");Serial.println(WiFi.localIP());
}
void loop(){sensors();serve();}
