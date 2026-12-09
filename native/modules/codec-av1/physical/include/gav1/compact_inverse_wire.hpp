#pragma once
namespace gav1 {
// Lossless fixed-width wire shared by host and NVRTC.
struct CompactInverseInput { int size,qindex,identity; short coeff[1024]; unsigned char prediction[4096]; };
struct CompactInverseOutput { int identity,status; short dequant[1024],residual[4096]; unsigned char recon[4096]; };
struct ProjectedInverseOutput { int identity,status; unsigned char recon[4096]; };
static_assert(sizeof(ProjectedInverseOutput)==4104);
static_assert(sizeof(int)==4 && sizeof(short)==2 && sizeof(unsigned char)==1);
static_assert(sizeof(CompactInverseInput)==6156 && sizeof(CompactInverseOutput)==14344);
}
