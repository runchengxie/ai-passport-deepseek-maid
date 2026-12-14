"""Run the actual USB worker against deterministic SDK/driver stubs, not hardware."""
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize('lab', [0, 1])
def test_actual_worker_short_write_stop_and_lease_lifetime(tmp_path, lab):
    root=Path(__file__).resolve().parents[1]
    files={
      'freertos/FreeRTOS.h':'#pragma once\nusing BaseType_t=int;\n#define pdPASS 1\n#define pdMS_TO_TICKS(x) (x)\n',
      'freertos/task.h':'#pragma once\nint xTaskCreate(void(*)(void*),const char*,unsigned,void*,unsigned,void*);\nvoid vTaskDelete(void*);\n',
      'esp_random.h':'#pragma once\n#include <cstdint>\nuint32_t esp_random();\n',
      'esp_timer.h':'#pragma once\n#include <cstdint>\nint64_t esp_timer_get_time();\n',
      'driver/usb_serial_jtag.h':'''#pragma once
#include <cstddef>
#include <cstdint>
#define ESP_OK 0
struct usb_serial_jtag_driver_config_t {unsigned tx_buffer_size,rx_buffer_size;};
bool usb_serial_jtag_is_driver_installed();
bool usb_serial_jtag_is_connected();
int usb_serial_jtag_driver_install(usb_serial_jtag_driver_config_t*);
int usb_serial_jtag_driver_uninstall();
int usb_serial_jtag_read_bytes(void*,uint32_t,uint32_t);
int usb_serial_jtag_write_bytes(const void*,size_t,uint32_t);
'''}
    for name,value in files.items():
        p=tmp_path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)
    src=tmp_path/'worker.cc'
    src.write_text(r'''
#include "firmware/main/local_terminal/usb_serial_link.h"
#include "firmware/main/local_terminal/usb_wire.h"
#include "firmware/main/local_terminal/usb_link_envelope.h"
#include "driver/usb_serial_jtag.h"
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstring>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>
std::atomic<bool> installed=false,attached=true,hold_read=false,in_read=false,stall=false;
std::atomic<int> stopped=0,closed=0,received=0;
bool install_fail=false,task_fail=false;
std::atomic<int64_t> clock_us=0;
std::mutex io;std::vector<uint8_t> input,output;
std::vector<std::thread> threads;
int xTaskCreate(void(*fn)(void*),const char*,unsigned,void* arg,unsigned,void*) {
 if(task_fail)return 0;
 threads.emplace_back([=]{fn(arg);});return 1;
}
void vTaskDelete(void*) {++stopped;}
uint32_t esp_random(){static uint32_t id=122;return ++id;}
int64_t esp_timer_get_time(){return clock_us.fetch_add(10000);}
bool usb_serial_jtag_is_driver_installed(){return installed;}
bool usb_serial_jtag_is_connected(){return attached;}
int usb_serial_jtag_driver_install(usb_serial_jtag_driver_config_t* c){assert(c->tx_buffer_size==512&&c->rx_buffer_size==(CONFIG_LOCAL_REPLAY_LAB ? 2048 : 512));if(install_fail)return -1;installed=true;return 0;}
int usb_serial_jtag_driver_uninstall(){installed=false;return 0;}
int usb_serial_jtag_write_bytes(const void* p,size_t size,uint32_t){
 if(stall)return 0;
 std::lock_guard<std::mutex> l(io);size=std::min<size_t>(3,size);
 auto b=static_cast<const uint8_t*>(p);output.insert(output.end(),b,b+size);return int(size);
}
int usb_serial_jtag_read_bytes(void* p,uint32_t n,uint32_t){
 in_read=true;while(hold_read)std::this_thread::yield();
 {std::lock_guard<std::mutex> l(io);n=std::min<size_t>(n,input.size());std::memcpy(p,input.data(),n);input.erase(input.begin(),input.begin()+n);}
 std::this_thread::sleep_for(std::chrono::milliseconds(1));return n;
}
template<class F> void wait(F f){auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(2);while(!f()){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}}
int main(){
 attached=false;{UsbSerialLink bad;assert(!bad.Connect());}attached=true;
 installed=true;{UsbSerialLink bad;assert(!bad.Connect());}installed=false;
 install_fail=true;{UsbSerialLink bad;assert(!bad.Connect());}install_fail=false;
 task_fail=true;{UsbSerialLink bad;assert(!bad.Connect());assert(!installed);}task_fail=false;
 {
  UsbSerialLink link;link.OnData([](const char* p,size_t n,bool binary){assert(binary&&std::string(p,n)=="reply");++received;});
  link.OnDisconnected([]{++closed;});assert(link.Connect());assert(link.Send("hello"));
  wait([]{std::lock_guard<std::mutex> l(io);return output.size()==25;});
  {std::lock_guard<std::mutex> l(io);UsbWire::Decoder d;int calls=0;for(auto b:output)d.Byte(b,0,[&](uint8_t k,const uint8_t* p,size_t n){bool binary=false;assert(UsbLinkEnvelope::Decode(124,k,p,n,binary));assert(!binary&&std::string(reinterpret_cast<const char*>(p),n)=="hello");++calls;});assert(calls==1);
   input={0,'A','P','U','1',2,0,16};} // plausible but damaged 4096-byte length
  wait([]{std::lock_guard<std::mutex> l(io);return input.empty();});
  auto observed=clock_us.load();wait([&]{return clock_us>=observed+30000;});
  clock_us+=7000000;observed=clock_us.load();
  wait([&]{return clock_us>=observed+30000;}); // existing idle polls expire pending frame
  assert(received==0&&closed==0&&link.IsConnected());
  {std::lock_guard<std::mutex> l(io);
   uint8_t out[100];auto n=UsbLinkEnvelope::Encode(124,true,reinterpret_cast<const uint8_t*>("reply"),5,out,sizeof out);input.assign(out,out+n);}
  wait([]{return received==1;});
 }
 wait([]{return stopped==1;});assert(!installed&&closed==0);
 // A close returns while the worker still owns the driver. It detaches callbacks.
 hold_read=true;in_read=false;
 auto old=std::make_unique<UsbSerialLink>();old->OnData([](const char*,size_t,bool){++received;});old->OnDisconnected([]{++closed;});assert(old->Connect());wait([]{return in_read.load();});
 for(int i=0;i<8;++i){assert(old->Send("queued"));}assert(!old->Send("overflow"));old.reset();
 UsbSerialLink next;assert(!next.Connect());hold_read=false;wait([]{return stopped==2;});assert(closed==0&&received==1);
 next.OnDisconnected([]{++closed;});assert(next.Connect());
 // Host attached but not reading: finite write deadline closes the link.
 stall=true;assert(next.Send("stalled"));wait([]{return stopped==3;});assert(!next.IsConnected()&&!installed&&closed==1);
 for(auto& t:threads)t.join();
}
''')
    binary=tmp_path/'worker'
    subprocess.run(['c++',f'-DCONFIG_LOCAL_REPLAY_LAB={lab}','-std=c++23','-pthread','-Wall','-Wextra','-Werror','-I',str(tmp_path),'-I',str(root),str(src),str(root/'firmware/main/local_terminal/usb_serial_link.cc'),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True,timeout=8)
