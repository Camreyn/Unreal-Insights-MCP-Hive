#include "UETraceExtractorRun.h"

#include "HAL/FileManager.h"
#include "HAL/PlatformFileManager.h"
#include "Interfaces/IPluginManager.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/OutputDeviceNull.h"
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
	bool bWritePrettyJson = true;
};

static bool ParseOptions(const TCHAR* CommandLine, FOptions& OutOptions, FString& OutError)
{
	if (!FParse::Value(CommandLine, TEXT("input="), OutOptions.InputTracePath))
	{
		OutError = TEXT("Missing required -input=<path-to-trace.utrace> argument.");
		return false;
	}

	if (!FParse::Value(CommandLine, TEXT("outdir="), OutOptions.OutputDirectory))
	{
		OutError = TEXT("Missing required -outdir=<output-directory> argument.");
		return false;
	}

	OutOptions.bMetadataOnly = FParse::Param(CommandLine, TEXT("metadataonly"));
	OutOptions.bWritePrettyJson = !FParse::Param(CommandLine, TEXT("compactjson"));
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

static TSharedPtr<FJsonObject> MakeGpuQueueObject(const TraceServices::FGpuQueueInfo& Queue)
{
	TSharedPtr<FJsonObject> Object = MakeShared<FJsonObject>();
	Object->SetNumberField(TEXT("queue_id"), Queue.Id);
	Object->SetNumberField(TEXT("gpu_index"), Queue.GPU);
	Object->SetNumberField(TEXT("queue_index"), Queue.Index);
	Object->SetNumberField(TEXT("queue_type"), Queue.Type);
	Object->SetStringField(TEXT("name"), Queue.Name ? Queue.Name : TEXT(""));
	Object->SetStringField(TEXT("display_name"), Queue.GetDisplayName());
	return Object;
}

static TSharedPtr<FJsonObject> MakeTimerObject(const TraceServices::FTimingProfilerTimer& Timer)
{
	TSharedPtr<FJsonObject> Object = MakeShared<FJsonObject>();
	Object->SetNumberField(TEXT("timer_id"), Timer.Id);
	Object->SetStringField(TEXT("name"), Timer.Name ? Timer.Name : TEXT(""));
	Object->SetStringField(TEXT("source_file"), Timer.File ? Timer.File : TEXT(""));
	Object->SetNumberField(TEXT("source_line"), Timer.Line);

	FString TimerType = TEXT("Unknown");
	switch (Timer.Type)
	{
	case TraceServices::ETimingProfilerTimerType::CpuScope:
		TimerType = TEXT("CPU");
		break;
	case TraceServices::ETimingProfilerTimerType::CpuSampling:
		TimerType = TEXT("CPUSampling");
		break;
	case TraceServices::ETimingProfilerTimerType::GpuScope:
		TimerType = TEXT("GPU");
		break;
	case TraceServices::ETimingProfilerTimerType::VerseSampling:
		TimerType = TEXT("Verse");
		break;
	default:
		break;
	}

	Object->SetStringField(TEXT("timer_type"), TimerType);
	return Object;
}

static TSharedPtr<FJsonObject> MakeLogObject(const TraceServices::FLogMessageInfo& Message)
{
	TSharedPtr<FJsonObject> Object = MakeShared<FJsonObject>();
	Object->SetNumberField(TEXT("message_index"), Message.Index);
	Object->SetNumberField(TEXT("time_seconds"), Message.Time);
	Object->SetStringField(TEXT("category"), Message.Category && Message.Category->Name ? Message.Category->Name : TEXT(""));
	Object->SetStringField(TEXT("file"), Message.File ? Message.File : TEXT(""));
	Object->SetStringField(TEXT("message"), Message.Message ? Message.Message : TEXT(""));
	Object->SetNumberField(TEXT("line"), Message.Line);
	Object->SetNumberField(TEXT("verbosity"), static_cast<int32>(Message.Verbosity));
	return Object;
}

static void AddSessionSummary(
	const TraceServices::IAnalysisSession& Session,
	const TraceServices::IThreadProvider& ThreadProvider,
	const TraceServices::IFrameProvider& FrameProvider,
	const TraceServices::ILogProvider& LogProvider,
	const TraceServices::ITimingProfilerProvider* TimingProvider,
	TSharedRef<FJsonObject> RootObject)
{
	RootObject->SetStringField(TEXT("trace_name"), Session.GetName());
	RootObject->SetNumberField(TEXT("trace_id"), Session.GetTraceId());
	RootObject->SetBoolField(TEXT("analysis_completed"), Session.IsAnalysisComplete());
	RootObject->SetNumberField(TEXT("duration_seconds"), Session.GetDurationSeconds());
	RootObject->SetNumberField(TEXT("base_datetime"), Session.GetBaseDateTime());
	RootObject->SetNumberField(TEXT("log_message_count"), static_cast<double>(LogProvider.GetMessageCount()));
	RootObject->SetNumberField(TEXT("game_frame_count"), static_cast<double>(FrameProvider.GetFrameCount(ETraceFrameType::TraceFrameType_Game)));
	RootObject->SetNumberField(TEXT("render_frame_count"), static_cast<double>(FrameProvider.GetFrameCount(ETraceFrameType::TraceFrameType_Rendering)));

	uint64 ThreadCount = 0;
	ThreadProvider.EnumerateThreads([&ThreadCount](const TraceServices::FThreadInfo&)
	{
		++ThreadCount;
	});
	RootObject->SetNumberField(TEXT("thread_count"), static_cast<double>(ThreadCount));

	if (TimingProvider)
	{
		uint32 TimerCount = 0;
		TimingProvider->ReadTimers([&TimerCount](const TraceServices::ITimingProfilerTimerReader& Reader)
		{
			TimerCount = Reader.GetTimerCount();
		});
		RootObject->SetNumberField(TEXT("timer_count"), static_cast<double>(TimerCount));

		if (TimingProvider->HasGpuTiming())
		{
			uint32 QueueCount = 0;
			TimingProvider->EnumerateGpuQueues([&QueueCount](const TraceServices::FGpuQueueInfo&)
			{
				++QueueCount;
			});
			RootObject->SetNumberField(TEXT("gpu_queue_count"), static_cast<double>(QueueCount));
		}
	}
}

static void AddThreads(const TraceServices::IThreadProvider& ThreadProvider, TSharedRef<FJsonObject> RootObject)
{
	TArray<TSharedPtr<FJsonValue>> Threads;
	ThreadProvider.EnumerateThreads([&Threads](const TraceServices::FThreadInfo& Thread)
	{
		Threads.Add(MakeShared<FJsonValueObject>(MakeThreadObject(Thread)));
	});
	RootObject->SetArrayField(TEXT("threads"), Threads);
}

static void AddFrames(const TraceServices::IFrameProvider& FrameProvider, TSharedRef<FJsonObject> RootObject)
{
	auto BuildFrameSummary = [&FrameProvider](ETraceFrameType FrameType)
	{
		TSharedPtr<FJsonObject> Summary = MakeShared<FJsonObject>();
		const uint64 Count = FrameProvider.GetFrameCount(FrameType);
		Summary->SetNumberField(TEXT("count"), static_cast<double>(Count));
		if (Count > 0)
		{
			if (const TraceServices::FFrame* First = FrameProvider.GetFrame(FrameType, 0))
			{
				Summary->SetNumberField(TEXT("first_start_time"), First->StartTime);
			}
			if (const TraceServices::FFrame* Last = FrameProvider.GetFrame(FrameType, Count - 1))
			{
				Summary->SetNumberField(TEXT("last_end_time"), Last->EndTime);
			}
		}
		return Summary;
	};

	RootObject->SetObjectField(TEXT("game_frames"), BuildFrameSummary(ETraceFrameType::TraceFrameType_Game));
	RootObject->SetObjectField(TEXT("render_frames"), BuildFrameSummary(ETraceFrameType::TraceFrameType_Rendering));
}

static void AddTimingData(const TraceServices::ITimingProfilerProvider& TimingProvider, TSharedRef<FJsonObject> RootObject, bool bMetadataOnly)
{
	TArray<TSharedPtr<FJsonValue>> GpuQueues;
	if (TimingProvider.HasGpuTiming())
	{
		TimingProvider.EnumerateGpuQueues([&GpuQueues](const TraceServices::FGpuQueueInfo& Queue)
		{
			GpuQueues.Add(MakeShared<FJsonValueObject>(MakeGpuQueueObject(Queue)));
		});
	}
	RootObject->SetArrayField(TEXT("gpu_queues"), GpuQueues);

	TArray<TSharedPtr<FJsonValue>> Timers;
	TArray<TSharedPtr<FJsonValue>> TimerHotspots;

	TimingProvider.ReadTimers([&](const TraceServices::ITimingProfilerTimerReader& Reader)
	{
		if (!bMetadataOnly)
		{
			const uint32 TimerCount = Reader.GetTimerCount();
			for (uint32 TimerIndex = 0; TimerIndex < TimerCount; ++TimerIndex)
			{
				if (const TraceServices::FTimingProfilerTimer* Timer = Reader.GetTimer(TimerIndex))
				{
					Timers.Add(MakeShared<FJsonValueObject>(MakeTimerObject(*Timer)));
				}
			}
		}
	});

	TraceServices::FCreateAggregationParams AggregationParams;
	AggregationParams.IntervalStart = 0.0;
	AggregationParams.IntervalEnd = TNumericLimits<double>::Max();
	AggregationParams.SortBy = TraceServices::FCreateAggregationParams::ESortBy::TotalInclusiveTime;
	AggregationParams.SortOrder = TraceServices::FCreateAggregationParams::ESortOrder::Descending;
	AggregationParams.TableEntryLimit = 25;
	AggregationParams.CpuThreadFilter = [](uint32)
	{
		return true;
	};

	if (TraceServices::ITable<TraceServices::FTimingProfilerAggregatedStats>* Aggregation = TimingProvider.CreateAggregation(AggregationParams))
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
				Hotspot->SetNumberField(TEXT("average_inclusive_time"), Row->AverageInclusiveTime);
				TimerHotspots.Add(MakeShared<FJsonValueObject>(Hotspot));
			}
			Reader->NextRow();
		}
		delete Aggregation;
	}

	if (!bMetadataOnly)
	{
		RootObject->SetArrayField(TEXT("timers"), Timers);
	}
	RootObject->SetArrayField(TEXT("timer_hotspots"), TimerHotspots);
}

static void AddLogWarnings(const TraceServices::ILogProvider& LogProvider, TSharedRef<FJsonObject> RootObject)
{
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
}

static bool SaveJson(const FString& OutputPath, const TSharedRef<FJsonObject>& RootObject, bool bPretty, FString& OutError)
{
	FString Json;
	auto Writer = bPretty
		? TJsonWriterFactory<TCHAR, TPrettyJsonPrintPolicy<TCHAR>>::Create(&Json)
		: TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Json);

	if (!FJsonSerializer::Serialize(RootObject, Writer))
	{
		OutError = FString::Printf(TEXT("Failed to serialize JSON output: %s"), *OutputPath);
		return false;
	}

	if (!FFileHelper::SaveStringToFile(Json, *OutputPath))
	{
		OutError = FString::Printf(TEXT("Failed to write JSON output: %s"), *OutputPath);
		return false;
	}

	return true;
}

static int32 ExtractTrace(const FOptions& Options)
{
	ITraceServicesModule& TraceServicesModule = FModuleManager::LoadModuleChecked<ITraceServicesModule>(TEXT("TraceServices"));
	TSharedPtr<TraceServices::IAnalysisService> AnalysisService = TraceServicesModule.GetAnalysisService();
	if (!AnalysisService.IsValid())
	{
		AnalysisService = TraceServicesModule.CreateAnalysisService();
	}
	if (!AnalysisService.IsValid())
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("Failed to create TraceServices analysis service."));
		return 2;
	}

	TSharedPtr<const TraceServices::IAnalysisSession> Session = AnalysisService->Analyze(*Options.InputTracePath);
	if (!Session.IsValid())
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("Failed to analyze trace file: %s"), *Options.InputTracePath);
		return 3;
	}

	TSharedRef<FJsonObject> RootObject = MakeShared<FJsonObject>();
	RootObject->SetStringField(TEXT("input_trace"), Options.InputTracePath);
	RootObject->SetStringField(TEXT("engine_version"), FEngineVersion::Current().ToString());
	RootObject->SetBoolField(TEXT("metadata_only"), Options.bMetadataOnly);

	{
		TraceServices::FAnalysisSessionReadScope SessionReadScope(*Session);
		const TraceServices::IThreadProvider& ThreadProvider = TraceServices::ReadThreadProvider(*Session);
		const TraceServices::IFrameProvider& FrameProvider = TraceServices::ReadFrameProvider(*Session);
		const TraceServices::ILogProvider& LogProvider = TraceServices::ReadLogProvider(*Session);
		const TraceServices::ITimingProfilerProvider* TimingProvider = TraceServices::ReadTimingProfilerProvider(*Session);

		AddSessionSummary(*Session, ThreadProvider, FrameProvider, LogProvider, TimingProvider, RootObject);
		AddThreads(ThreadProvider, RootObject);
		AddFrames(FrameProvider, RootObject);
		AddLogWarnings(LogProvider, RootObject);

		if (TimingProvider)
		{
			AddTimingData(*TimingProvider, RootObject, Options.bMetadataOnly);
		}
	}

	IPlatformFile& PlatformFile = FPlatformFileManager::Get().GetPlatformFile();
	PlatformFile.CreateDirectoryTree(*Options.OutputDirectory);

	const FString OutputPath = FPaths::Combine(Options.OutputDirectory, TEXT("trace_summary.json"));
	FString Error;
	if (!SaveJson(OutputPath, RootObject, Options.bWritePrettyJson, Error))
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("%s"), *Error);
		return 4;
	}

	UE_LOG(LogUETraceExtractor, Display, TEXT("Wrote trace summary to %s"), *OutputPath);
	return 0;
}

} // namespace UE::TraceExtractor

int32 RunUETraceExtractor(const TCHAR* CommandLine)
{
	using namespace UE::TraceExtractor;

	FTaskTagScope Scope(ETaskTag::EGameThread);
	FCommandLine::Set(CommandLine);
	FPlatformMisc::SetUBTTargetName(TEXT("UETraceExtractor"));

	const TCHAR* ExtraArgs = TEXT("-unattended -nopause -nosplash");
	const FString PreInitCommandLine = FString::Printf(TEXT("%s %s"), CommandLine, ExtraArgs);
	const int32 PreInitResult = GEngineLoop.PreInit(*PreInitCommandLine);

	ON_SCOPE_EXIT
	{
		GEngineLoop.AppPreExit();
		GEngineLoop.AppExit();
	};

	if (PreInitResult != 0)
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("GEngineLoop.PreInit failed (%d)."), PreInitResult);
		return PreInitResult;
	}

	FOptions Options;
	FString Error;
	if (!ParseOptions(FCommandLine::Get(), Options, Error))
	{
		UE_LOG(LogUETraceExtractor, Error, TEXT("%s"), *Error);
		UE_LOG(LogUETraceExtractor, Display, TEXT("Usage: UETraceExtractor.exe -input=<trace.utrace> -outdir=<output-dir> [-metadataonly] [-compactjson]"));
		return 1;
	}

	return ExtractTrace(Options);
}
