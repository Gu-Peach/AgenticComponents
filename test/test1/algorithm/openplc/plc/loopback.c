/* V4 lab OpenPLC native I/O plugin. One local client and one FC16/FC03
 * exchange per frame. No process, behavior, sensor or goal logic here.
 * The inactive bank is filled from an entire PDU before publication.
 * The runtime journal receives it at the next cycle_start. */
#include "plugin_types.h"
#include <arpa/inet.h>
#include <netinet/tcp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/socket.h>
#include <stdatomic.h>
#include <errno.h>

#define MAXW 123
static plugin_runtime_args_t io;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t ready = PTHREAD_COND_INITIALIZER;
static uint16_t banks[2][MAXW], reply[2][MAXW];
static int queue_idx, reply_idx, pending, ni, no, wired;
static int server=-1;
static _Atomic int client=-1, running=0;
static pthread_t worker;
static unsigned long writes, reads, published, timedout, errors;

static unsigned u16(const unsigned char *p) { return p[0]*256u+p[1]; }
static void put(unsigned char *p, unsigned x) { p[0]=x>>8; p[1]=x&255; }
static int send_all(int s,const unsigned char *p,int n) {
    while(n>0) { int k=send(s,p,n,MSG_NOSIGNAL); if(k<=0) return -1; n-=k; p+=k; }
    return 0;
}
static void *serve(void *unused) {
    (void)unused;
    int s=accept(server,NULL,NULL);
    if(s<0) return NULL;
    client=s;
    int on=1; setsockopt(s,IPPROTO_TCP,TCP_NODELAY,&on,sizeof(on));
    unsigned char buf[268];
    while(running) {
        if(recv(s,buf,7,MSG_WAITALL)!=7) break;
        int n=(int)u16(buf+4)-1;
        if(u16(buf+2)||buf[6]!=1||n<5||n>253||recv(s,buf+7,n,MSG_WAITALL)!=n) break;
        const int offset=u16(buf+8), size=u16(buf+10);
        if(buf[7]==16 && offset==0 && size==ni && n==6+2*ni && buf[12]==2*ni) {
            pthread_mutex_lock(&lock);
            if(pending) {errors++; pthread_mutex_unlock(&lock); break;}
            int next=queue_idx^1;
            for(int i=0;i<ni;i++) banks[next][i]=u16(buf+13+2*i);
            queue_idx=next; pending=1; writes++;
            pthread_mutex_unlock(&lock);
            put(buf+4,6);
            if(send_all(s,buf,12)) break;
        } else if(buf[7]==3 && offset==256 && n==5 && size==no) {
            struct timespec limit; clock_gettime(CLOCK_REALTIME,&limit);
            limit.tv_nsec+=200000000;
            if(limit.tv_nsec>=1000000000){limit.tv_nsec-=1000000000;limit.tv_sec++;}
            pthread_mutex_lock(&lock);
            while(running && (pending || reply[reply_idx][0]!=banks[queue_idx][0]
                              || reply[reply_idx][1]!=banks[queue_idx][1])) {
                if(pthread_cond_timedwait(&ready,&lock,&limit)==ETIMEDOUT){timedout++;break;}
            }
            put(buf+4,3+2*no);buf[8]=2*no;
            for(int i=0;i<no;i++) put(buf+9+2*i,reply[reply_idx][i]);
            reads++;
            pthread_mutex_unlock(&lock);
            if(send_all(s,buf,9+2*no)) break;
        } else {
            buf[7]|=128; buf[8]=2; put(buf+4,3);
            if(send_all(s,buf,9)) break;
        }
    }
    client=-1; close(s); return NULL;
}

int set_image_sizes(const uint32_t *sizes,uint32_t count) {
    if(count<=IMAGE_TABLE_INT_OUTPUT) return -1;
    ni=atoi(getenv("V4_IW")?getenv("V4_IW"):"120");
    no=atoi(getenv("V4_QW")?getenv("V4_QW"):"48");
    if(ni<3||no<3||ni>MAXW||no>MAXW) return -1;
    wired=(sizes[IMAGE_TABLE_INT_INPUT]>=(unsigned)ni && sizes[IMAGE_TABLE_INT_OUTPUT]>=(unsigned)no);
    return 0;
}
int init(void *args) {
    if(!args) return -1;
    memcpy(&io,args,sizeof(io));return 0;
}
int start_loop(void) {
    if(!wired || running) return -1;
    struct sockaddr_in addr={.sin_family=AF_INET,.sin_port=0,.sin_addr={.s_addr=htonl(INADDR_LOOPBACK)}};
    socklen_t len=sizeof(addr);
    server=socket(AF_INET,SOCK_STREAM,0);
    if(server<0||bind(server,(void*)&addr,len)||listen(server,1)||getsockname(server,(void*)&addr,&len))return -1;
    running=1;
    if(pthread_create(&worker,NULL,serve,NULL))return -1;
    FILE *f=fopen("io.tmp","w"); if(!f) return -1;
    fprintf(f,"{\"port\":%u,\"iw\":%d,\"qw\":%d,\"program_md5\":\"%s\"}\n",ntohs(addr.sin_port),ni,no,io.program_md5);
    fclose(f);return rename("io.tmp","io.json");
}
void cycle_start(void) {
    if(!running) return;
    pthread_mutex_lock(&lock);
    if(pending) {
        for(int i=0;i<ni;i++)
            if(io.journal_write_int(5,i,banks[queue_idx][i])!=0)errors++;
        pending=0; published++;
    }
    pthread_mutex_unlock(&lock);
}
void cycle_end(void) {
    if(!running) return;
    uint16_t temp[MAXW]={0};
    io.image_lock();
    for(int i=0;i<no;i++) if(io.int_output[i]) temp[i]=*io.int_output[i];
    io.image_unlock();
    pthread_mutex_lock(&lock);
    reply_idx^=1;memcpy(reply[reply_idx],temp,no*sizeof(uint16_t));
    pthread_cond_signal(&ready);
    pthread_mutex_unlock(&lock);
}
void stop_loop(void) {
    if(!atomic_exchange(&running,0))return;
    shutdown(server,SHUT_RDWR);
    int s=atomic_load(&client); if(s>=0)shutdown(s,SHUT_RDWR);
    pthread_mutex_lock(&lock);pthread_cond_broadcast(&ready);pthread_mutex_unlock(&lock);
    pthread_join(worker,NULL);close(server);server=-1;
    FILE *f=fopen("iostats.json","w");if(!f)return;
    fprintf(f,"{\"writes\":%lu,\"reads\":%lu,\"published\":%lu,\"read_timeouts\":%lu,\"errors\":%lu}\n",
            writes,reads,published,timedout,errors);
    fclose(f);
}
void cleanup(void){ stop_loop(); }
