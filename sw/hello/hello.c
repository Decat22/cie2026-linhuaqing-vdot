#include <klib.h>

int main()
{
  __asm__ volatile ("csrs mstatus, %0" :: "r"(0x600UL) : "memory");
  printf("hello xiangshan, I am 林淮青, IP address: 192.168.74.128\n");
  return 0;
}
