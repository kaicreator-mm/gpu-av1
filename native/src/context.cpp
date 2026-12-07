#include "gav1/context.h"
#include <memory>
#include <new>
#include <vector>
namespace {
bool cc(gav1_coeff_context c){return c.cul_level<=63&&c.dc_category<=2;}
bool valid_cell(const gav1_context_cell& c){
    if(c.present!=1||(c.partition_size!=32&&c.partition_size!=64)||c.skip>1||
       c.mv_y<-128||c.mv_y>128||c.mv_x<-128||c.mv_x>128||c.mv_y%4||c.mv_x%4)return false;
    for(auto p:c.plane)if(!cc(p)||(c.skip&&(p.cul_level||p.dc_category)))return false;
    for(auto t:c.luma)if((t.size!=16&&t.size!=32&&t.size!=64)||t.size>c.partition_size||!cc(t.coeff)||(c.skip&&(t.coeff.cul_level||t.coeff.dc_category)))return false;
    return true;
}
}
struct gav1_context_grid{
    uint32_t cols,rows,next{};
    std::vector<gav1_context_cell> cells;
};
extern "C" gav1_status gav1_context_create(uint32_t w,uint32_t h,gav1_context_grid **out){
    if(!out||*out)return GAV1_INVALID;
    if(!((w==640&&h==384)||(w==1920&&h==1088)))return GAV1_UNSUPPORTED;
    try{auto p=std::make_unique<gav1_context_grid>();p->cols=w/32;p->rows=h/32;p->cells.resize(size_t(p->cols)*p->rows);*out=p.release();return GAV1_OK;}
    catch(const std::bad_alloc&){return GAV1_NO_MEMORY;}catch(...){return GAV1_INVALID;}
}
extern "C" gav1_status gav1_context_get(const gav1_context_grid *g,int32_t x,int32_t y,gav1_context_cell *out){
    if(!g||!out)return GAV1_INVALID;
    *out=(x<0||y<0||uint32_t(x)>=g->cols||uint32_t(y)>=g->rows)?gav1_context_cell{}:g->cells[size_t(y)*g->cols+x];return GAV1_OK;
}
extern "C" gav1_status gav1_context_commit_sb(gav1_context_grid *g,uint32_t sb,const gav1_context_cell c[4]){
    if(!g||!c||sb!=g->next||sb>=g->cols*g->rows/4)return GAV1_INVALID;
    for(unsigned i=0;i<4;i++)if(!valid_cell(c[i]))return GAV1_INVALID;
    // A root 64 hypothesis is indivisible; no mixed 32/64 cells.
    for(unsigned i=1;i<4;i++)if(c[i].partition_size!=c[0].partition_size)return GAV1_INVALID;
    if(c[0].partition_size==64)for(unsigned i=1;i<4;i++)if(c[i].skip!=c[0].skip||c[i].mv_y!=c[0].mv_y||c[i].mv_x!=c[0].mv_x)return GAV1_INVALID;
    uint32_t x=2*(sb%(g->cols/2)),y=2*(sb/(g->cols/2));
    for(unsigned i=0;i<4;i++)g->cells[size_t(y+i/2)*g->cols+x+i%2]=c[i];
    ++g->next;return GAV1_OK;
}
extern "C" uint32_t gav1_context_committed(const gav1_context_grid *g){return g?g->next:0;}
extern "C" void gav1_context_destroy(gav1_context_grid *g){delete g;}
