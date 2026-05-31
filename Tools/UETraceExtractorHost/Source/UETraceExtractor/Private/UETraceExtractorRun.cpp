#include "UETraceExtractorRun.h"

#include "HAL/PlatformFileManager.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "Modules/ModuleManager.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"

#include "TraceServices/AnalysisService.h"
#include "TraceServices/ITraceServicesModule.h"
#include "TraceServices/Model/AnalysisSession.h"
#include "TraceServices/Model/Frames.h"
#include "TraceServices/Model/Log.h"
#include "TraceServices/Model/Threads.h"
#include "TraceServices/Model/TimingProfiler.h"

DEFINE_LOG_CATEGORY_STATIC(LogUETraceExtractor, Log, All);

namespace UE::TraceExtractor
{

struct FOptions
{
	FString InputTracePath;
	FString OutputDirectory;
	bool bMetadataOnly = false;
};

static bool ParseOptions(const TCHAR* CommandLine, FOptions& OutOptions, FString& OutError)
{
	if (!FParse::Value(CommandLine, TEXT("input="), OutOptions.InputTracePath))
	{
		OutError = TEXT("Missing required -input=<trace.utrace> argument.");
		return false;
	}

	if (!FParse::Value(CommandLine, TEXT("outdir="), OutOptions.OutputDirectory))
	{
		OutError = TEXT("Missing required -outdir=<output-directory> argument.");
		return false;
	}

	OutOptions.bMetadataOnly = FParse::Param(CommandLine, TEXT("metadataonly"));
	return true;
}

static TSharedPtr<FJsonObject> MakeThreadObject(const TraceServices::FThreadInfo& Thread)
{
	TSharedPtr<FJsonObject> Object = MakeShared<FJsonObject>();
	Object->SetNumberField(TEXT("thread_id"), Thread.Id);
	Object->SetStringField(TEXT("name"), Thread.Name ? Thread.Name : TEXT(""));
	Object->SetStringField(TEXT("group_name"), Thread.GroupName ? Thread.GroupName : TEXT(""));
	return Object;
}

static TSharedPtr<FJsonObject> MakeLogObject(const TraceServices::FLogMessageInfo& Message)
{
	TSharedPtr<FJsonObject> Object = MakeShared<FJsonObject>();
	Object->SetNumberField(TEXT("message_index"), Message.Index);
	Object->SetNumberField(TEXT("time_seconds"), Message.Time);
	Object->SetStringField(TEXT("category"), Message.Category && Message.Category->Name ? Message.Category->Name : TEXT(""));
	Object->SetStringField(TEXT("message"), Message.Message ? Message.Message : TEXT(""));
	Object->SetNumberField(TEXT("verbosity"), static_cast<int32>(Message.Verbosity));
	return Object;
}

static void BuildSummaryJson(
	const TraceServices::IAnalysisSession& Session,
	const TraceServices::IThreadProvider& ThreadProvider,
	const TraceServices::IFrameProvider& FrameProvider,
	const TraceServices::ILogProvider& LogProvider,
	const TraceServices::ITimingProfilerProvider* TimingProvider,
	bool bMetadataOnly,
	TSharedRef<FJsonObject> RootObject)
{
	RootObject->SetStringField(TEXT("trace_name"), Session.GetName());
	RootObject->SetNumberField(TEXT("trace_id"), Session.GetTraceId());
	RootObject->SetBoolField(TEXT("analysis_completed"), Session.IsAnalysisComplete());
	RootObject->SetNumberField(TEXT("duration_seconds"), Session.GetDurationSeconds());
	RootObject->SetNumberField(TEXT("game_frame_count"), static_cast<double>(FrameProvider.GetFrameCount(ETraceFrameType::TraceFrameType_Game)));
	RootObject->SetNumberField(TEXT("render_frame_count"), static_cast<double>(FrameProvider.GetFrameCount(ETraceFrameType::TraceFrameType_Rendering)));
	RootObject->SetBoolField(TEXT("metadata_only"), bMetadataOnly);

	TArray<TSharedPtr<FJsonValue>> Threads;
	ThreadProvider.EnumerateThreads([&Threads](const TraceServices::FThreadInfo& Thread)
	{
		Threads.Add(MakeShared<FJsonValueObject>(MakeThreadObject(Thread)));
	});
	RootObject->SetArrayField(TEXT("threads"), Threads);

	TArray<TSharedPtr<FJsonValue>> Warnings;
	const uint64 MessageCount = LogProvider.GetMessageCount();
	const uint64 StartIndex = MessageCount > 250 ? MessageCount - 250 : 0;
	LogProvider.EnumerateMessagesByIndex(StartIndex, MessageCount, [&Warnings](const TraceServices::FLogMessageInfo& Message)
	{
		if (Message.Verbosity == ELogVerbosity::Warning || Message.Verbosity == ELogVerbosity::Error)
		{
			Warnings.Add(MakeShared<FJsonValueObject>(MakeLogObject(Message)));
		}
	});
	RootObject->SetArrayField(TEXT("log_warnings"), Warnings);

	if (TimingProvider)
	{
		uint32 TimerCount = 0;
		TimingProvider->ReadTimers([&TimerCount](const TraceServices::ITimingProfilerTimerReader& Reader)
		{
			TimerCount = Reader.GetTimerCount();
		});
		RootObject->SetNumberField(TEXT("timer_count"), static_cast<double>(TimerCount));

		TraceServices::FCreateAggregationParams AggregationParams;
		AggregationParams.IntervalStart = 0.0;
		AggregationParams.IntervalEnd = TNumericLimits<double>::Max();
		AggregationParams.SortBy = TraceServices::FCreateAggregationParams::ESortBy::TotalInclusiveTime;
		AggregationParams.SortOrder = TraceServices::FCreateAggregationParams::ESortOrder::Descending;
		AggregationParams.TableEntryLimit = 20;
		AggregationParams.CpuThreadFilter = [](uint32)
		{
			return true;
		};

		TArray<TSharedPtr<FJsonValue>> Hotspots;
		if (TraceServices::ITable<TraceServices::FTimingProfilerAggregatedStats>* Aggregation = TimingProvider->CreateAggregation(AggregationParams))
		{
			TUniquePtr<TraceServices::ITableReader<TraceServices::FTimingProfilerAggregatedStats>> Reader(Aggregation->CreateReader());
			for (uint64 RowIndex = 0; RowIndex < Aggregation->GetRowCount(); ++RowIndex)
			{
				Reader->SetRowIndex(RowIndex);
				if (const TraceServices::FTimingProfilerAggregatedStats* Row = Reader->GetCurrentRow())
				{
					TSharedPtr<FJsonObject> Hotspot = MakeShared<FJsonObject>();
					Hotspot->SetNumberField(TEXT("timer_id"), Row->Timer ? Row->Timer->Id : -1);
					Hotspot->SetStringField(TEXT("timer_name"), Row->Timer && Row->Timer->Name ? Row->Timer->Name : TEXT(""));
					Hotspot->SetNumberField(TEXT("instance_count"), static_cast<double>(Row->InstanceCount));
					Hotspot->SetNumberField(TEXT("total_inclusive_time"), Row->TotalInclusiveTime);
					Hotspot->SetNumberField(TEXT("max_inclusive_time"), Row->MaxInclusiveTime);
					Hotspots.Add(MakeShared<FJsonValueObject>(Hotspot));
				}
				Reader->NextRow();
			}
			delete Aggregation;
		}

		RootObject->SetArrayField(TEXT("timer_hotspots"), Hotspots);
	}
}

static int32 Extract(const FOptions& Options)
{
	ITraceServicesModule& TraceServicesModule = FModuleManager::LoadModuleChecked<ITraceServicesModule>(TEXT("TraceServices"));
	TSharedPtr<TraceServices::IAnalysisService> AnalysisService = TraceServicesModule.GetAnalysisService();
	if (!AnalysisService.IsValid())
	{
		AnalysisService = TraceServicesModule.CreateAnalysisService();
	}
	if (!AnalysisService.IsValid())
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("Failed to create analysis service."));
		return 2;
	}

	TSharedPtr<const TraceServices::IAnalysisSession> Session = AnalysisService->Analyze(*Options.InputTracePath);
	if (!Session.IsValid())
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("Failed to analyze trace: %s"), *Options.InputTracePath);
		return 3;
	}

	TSharedRef<FJsonObject> RootObject = MakeShared<FJsonObject>();
	RootObject->SetStringField(TEXT("input_trace"), Options.InputTracePath);

	{
		TraceServices::FAnalysisSessionReadScope Scope(*Session);
		const TraceServices::IThreadProvider& ThreadProvider = TraceServices::ReadThreadProvider(*Session);
		const TraceServices::IFrameProvider& FrameProvider = TraceServices::ReadFrameProvider(*Session);
		const TraceServices::ILogProvider& LogProvider = TraceServices::ReadLogProvider(*Session);
		const TraceServices::ITimingProfilerProvider* TimingProvider = TraceServices::ReadTimingProfilerProvider(*Session);
		BuildSummaryJson(*Session, ThreadProvider, FrameProvider, LogProvider, TimingProvider, Options.bMetadataOnly, RootObject);
	}

	IPlatformFile& PlatformFile = FPlatformFileManager::Get().GetPlatformFile();
	PlatformFile.CreateDirectoryTree(*Options.OutputDirectory);

	FString OutputJson;
	auto Writer = TJsonWriterFactory<TCHAR, TPrettyJsonPrintPolicy<TCHAR>>::Create(&OutputJson);
	if (!FJsonSerializer::Serialize(RootObject, Writer))
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("Failed to serialize trace summary."));
		return 4;
	}

	const FString OutputPath = FPaths::Combine(Options.OutputDirectory, TEXT("trace_summary.json"));
	if (!FFileHelper::SaveStringToFile(OutputJson, *OutputPath))
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("Failed to save %s"), *OutputPath);
		return 5;
	}

	UE_LOG(LogUETraceExtractor, Display, TEXT("Wrote %s"), *OutputPath);
	return 0;
}

} // namespace UE::TraceExtractor

int32 RunUETraceExtractor(const TCHAR* CommandLine)
{
	using namespace UE::TraceExtractor;

	FTaskTagScope Scope(ETaskTag::EGameThread);
	FCommandLine::Set(CommandLine);
	FPlatformMisc::SetUBTTargetName(TEXT("UETraceExtractor"));

	const int32 PreInitResult = GEngineLoop.PreInit(*FString::Printf(TEXT("%s -unattended -nopause -nosplash"), CommandLine));
	ON_SCOPE_EXIT
	{
		GEngineLoop.AppPreExit();
		GEngineLoop.AppExit();
	};

	if (PreInitResult != 0)
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("PreInit failed (%d)"), PreInitResult);
		return PreInitResult;
	}

	FOptions Options;
	FString Error;
	if (!ParseOptions(FCommandLine::Get(), Options, Error))
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("%s"), *Error);
		UE_LOG(LogUETraceExtractor, Display, TEXT("Usage: UETraceExtractor.exe -input=<trace.utrace> -outdir=<dir> [-metadataonly]"));
		return 1;
	}

	return Extract(Options);
}
