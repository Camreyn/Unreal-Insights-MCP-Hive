#include "HAL/Platform.h"
#include "RequiredProgramMainCPPInclude.h"

#if IS_PROGRAM
IMPLEMENT_APPLICATION(UETraceExtractor, "UETraceExtractor");
#else
FEngineLoop GEngineLoop;
#endif
