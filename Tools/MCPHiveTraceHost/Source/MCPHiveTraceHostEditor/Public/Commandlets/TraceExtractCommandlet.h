#pragma once

#include "Commandlets/Commandlet.h"
#include "TraceExtractCommandlet.generated.h"

UCLASS()
class MCPHIVETRACEHOSTEDITOR_API UTraceExtractCommandlet : public UCommandlet
{
	GENERATED_BODY()

public:
	UTraceExtractCommandlet();

	virtual int32 Main(const FString& Params) override;
};
