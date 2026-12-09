#pragma once
namespace gav1 {
// Lossless fixed-width wire shared by host and NVRTC.
struct CompactInverseInput { int size,qindex,identity; short coeff[1024]; unsigned char prediction[4096]; };
struct CompactInverseOutput { int identity,status; short dequant[1024],residual[4096]; unsigned char recon[4096]; };
// Offsets refer to the admitted immutable input version.
struct SharedInverseInput { int size,qindex,identity; unsigned coeff_offset,prediction_offset; };
static_assert(sizeof(SharedInverseInput)==20);
struct ResidentInverseInput {int size,qindex,identity;unsigned coeff_offset,reference_offset,stride;};
static_assert(sizeof(ResidentInverseInput)==24);
struct ProjectedInverseOutput { int identity,status; unsigned char recon[4096]; };
static_assert(sizeof(ProjectedInverseOutput)==4104);
static_assert(sizeof(int)==4 && sizeof(short)==2 && sizeof(unsigned char)==1);
static_assert(sizeof(CompactInverseInput)==6156 && sizeof(CompactInverseOutput)==14344);
}
