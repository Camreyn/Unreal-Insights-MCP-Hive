#include "Commandlets/TraceExtractCommandlet.h"

#include "HAL/PlatformFileManager.h"
#include "Containers/Set.h"
#include "Misc/EngineVersion.h"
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

#include UE_INLINE_GENERATED_CPP_BY_NAME(TraceExtractCommandlet)

DEFINE_LOG_CATEGORY_STATIC(LogTraceExtractCommandlet, Log, All);

namespace MCPHiveTrace
{

struct FExtractOptions
{
	FString InputTracePath;
	FString OutputDirectory;
	bool bMetadataOnly = false;
};

static bool ParseOptions(const FString& Params, FExtractOptions& OutOptions, FString& OutError)
{
	if (!FParse::Value(*Params, TEXT("input="), OutOptions.InputTracePath))
	{
		OutError = TEXT("Missing -input=<trace.utrace>.");
		return false;
	}

	if (!FParse::Value(*Params, TEXT("outdir="), OutOptions.OutputDirectory))
	{
		OutError = TEXT("Missing -outdir=<directory>.");
		return false;
	}

	OutOptions.bMetadataOnly = FParse::Param(*Params, TEXT("metadataonly"));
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

static FString TimingProfilerTimerTypeToString(const TraceServices::ETimingProfilerTimerType Type)
{
	switch (Type)
	{
	case TraceServices::ETimingProfilerTimerType::CpuScope:
		return TEXT("CPU");
	case TraceServices::ETimingProfilerTimerType::CpuSampling:
		return TEXT("CPU_SAMPLING");
	case TraceServices::ETimingProfilerTimerType::GpuScope:
		return TEXT("GPU");
	case TraceServices::ETimingProfilerTimerType::VerseSampling:
		return TEXT("VERSE");
	default:
		return TEXT("UNKNOWN");
	}
}

static TSharedPtr<FJsonObject> MakeTimerObject(const TraceServices::FTimingProfilerTimer& Timer)
{
	TSharedPtr<FJsonObject> Object = MakeShared<FJsonObject>();
	Object->SetNumberField(TEXT("timer_id"), Timer.Id);
	Object->SetStringField(TEXT("name"), Timer.Name ? Timer.Name : TEXT(""));
	Object->SetStringField(TEXT("timer_type"), *TimingProfilerTimerTypeToString(Timer.Type));
	Object->SetStringField(TEXT("source_file"), Timer.File ? Timer.File : TEXT(""));
	Object->SetNumberField(TEXT("source_line"), static_cast<double>(Timer.Line));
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

static TSharedPtr<FJsonObject> MakeFrameObject(const TraceServices::FFrame& Frame)
{
	TSharedPtr<FJsonObject> Object = MakeShared<FJsonObject>();
	const double Duration = Frame.EndTime - Frame.StartTime;
	Object->SetNumberField(TEXT("frame_index"), static_cast<double>(Frame.Index));
	Object->SetNumberField(TEXT("start_time"), Frame.StartTime);
	Object->SetNumberField(TEXT("end_time"), Frame.EndTime);
	Object->SetNumberField(TEXT("duration"), Duration);
	return Object;
}

static bool IsFiniteFrame(const TraceServices::FFrame& Frame)
{
	const double Duration = Frame.EndTime - Frame.StartTime;
	return FMath::IsFinite(Frame.StartTime) && FMath::IsFinite(Frame.EndTime) && FMath::IsFinite(Duration);
}

struct FSlowFrameRange
{
	uint64 FrameIndex = 0;
	double StartTime = 0.0;
	double EndTime = 0.0;
	double Duration = 0.0;
};

static void AppendSlowFrameCandidate(TArray<FSlowFrameRange>& SlowFrames, const TraceServices::FFrame& Frame, const int32 Limit)
{
	if (!IsFiniteFrame(Frame))
	{
		return;
	}

	FSlowFrameRange Candidate;
	Candidate.FrameIndex = Frame.Index;
	Candidate.StartTime = Frame.StartTime;
	Candidate.EndTime = Frame.EndTime;
	Candidate.Duration = Frame.EndTime - Frame.StartTime;
	SlowFrames.Add(Candidate);
	SlowFrames.Sort([](const FSlowFrameRange& Left, const FSlowFrameRange& Right)
	{
		return Left.Duration > Right.Duration;
	});
	if (SlowFrames.Num() > Limit)
	{
		SlowFrames.SetNum(Limit);
	}
}

static bool FindContainingSlowFrame(const TArray<FSlowFrameRange>& SlowFrames, const double EventStartTime, uint64& OutFrameIndex)
{
	for (const FSlowFrameRange& Frame : SlowFrames)
	{
		if (EventStartTime >= Frame.StartTime && EventStartTime <= Frame.EndTime)
		{
			OutFrameIndex = Frame.FrameIndex;
			return true;
		}
	}
	return false;
}

static bool SaveJson(const FString& OutputPath, const TSharedRef<FJsonObject>& RootObject)
{
	FString Json;
	auto Writer = TJsonWriterFactory<TCHAR, TPrettyJsonPrintPolicy<TCHAR>>::Create(&Json);
	if (!FJsonSerializer::Serialize(RootObject, Writer))
	{
		return false;
	}
	return FFileHelper::SaveStringToFile(Json, *OutputPath);
}

static TSharedRef<FJsonObject> BuildMetadataObject(
	const FExtractOptions& Options,
	const TraceServices::IAnalysisSession& Session,
	const int32 ThreadCount,
	const int32 CpuThreadCount,
	const int32 GpuThreadRows,
	const int32 TimerCount,
	const int32 GameFrameCount,
	const int32 RenderFrameCount,
	const int32 TimingEventCount,
	const int32 TimingEventFrameCoverage,
	const int32 TimingEventFrameLimit,
	const int32 WarningCount,
	const int32 GpuQueueCount,
	const TArray<TSharedPtr<FJsonValue>>& Hotspots)
{
	TSharedRef<FJsonObject> Metadata = MakeShared<FJsonObject>();
	const FString TraceBaseName = FPaths::GetBaseFilename(Options.InputTracePath);
	Metadata->SetStringField(TEXT("trace_id"), TraceBaseName);
	Metadata->SetStringField(TEXT("trace_name"), TraceBaseName);
	Metadata->SetStringField(TEXT("source_utrace_path"), Options.InputTracePath);
	Metadata->SetStringField(TEXT("engine_version"), FEngineVersion::Current().ToString());
	Metadata->SetStringField(TEXT("extractor_version"), TEXT("commandlet-v4"));
	Metadata->SetStringField(TEXT("generated_by"), TEXT("TraceExtractCommandlet"));
	Metadata->SetBoolField(TEXT("analysis_completed"), Session.IsAnalysisComplete());
	Metadata->SetNumberField(TEXT("trace_duration_seconds"), Session.GetDurationSeconds());
	Metadata->SetNumberField(TEXT("thread_count_exported"), ThreadCount);
	Metadata->SetNumberField(TEXT("cpu_thread_count"), CpuThreadCount);
	Metadata->SetNumberField(TEXT("gpu_thread_rows"), GpuThreadRows);
	Metadata->SetNumberField(TEXT("timer_count_exported"), TimerCount);
	Metadata->SetNumberField(TEXT("timer_stats_row_count"), Hotspots.Num());
	Metadata->SetNumberField(TEXT("gpu_queue_count"), GpuQueueCount);
	Metadata->SetNumberField(TEXT("game_frame_count"), GameFrameCount);
	Metadata->SetNumberField(TEXT("render_frame_count"), RenderFrameCount);
	Metadata->SetNumberField(TEXT("timing_event_count"), TimingEventCount);
	Metadata->SetNumberField(TEXT("timing_event_frame_coverage"), TimingEventFrameCoverage);
	Metadata->SetNumberField(TEXT("timing_event_frame_limit"), TimingEventFrameLimit);
	Metadata->SetNumberField(TEXT("warning_count"), WarningCount);
	Metadata->SetBoolField(TEXT("metadata_only"), Options.bMetadataOnly);
	Metadata->SetArrayField(TEXT("top_timer_hotspots"), Hotspots);
	return Metadata;
}

static int32 ExtractTrace(const FExtractOptions& Options)
{
	ITraceServicesModule& TraceServicesModule = FModuleManager::LoadModuleChecked<ITraceServicesModule>(TEXT("TraceServices"));
	TSharedPtr<TraceServices::IAnalysisService> AnalysisService = TraceServicesModule.GetAnalysisService();
	if (!AnalysisService.IsValid())
	{
		AnalysisService = TraceServicesModule.CreateAnalysisService();
	}
	if (!AnalysisService.IsValid())
	{
		UE_LOG(LogTraceExtractCommandlet, Error, TEXT("Failed to create TraceServices analysis service."));
		return 2;
	}

	TSharedPtr<const TraceServices::IAnalysisSession> Session = AnalysisService->Analyze(*Options.InputTracePath);
	if (!Session.IsValid())
	{
		UE_LOG(LogTraceExtractCommandlet, Error, TEXT("Failed to analyze trace file: %s"), *Options.InputTracePath);
		return 3;
	}

	TSharedRef<FJsonObject> RootObject = MakeShared<FJsonObject>();
	RootObject->SetStringField(TEXT("input_trace"), Options.InputTracePath);
	RootObject->SetBoolField(TEXT("metadata_only"), Options.bMetadataOnly);
	TSharedRef<FJsonObject> MetadataObject = MakeShared<FJsonObject>();
	int32 ThreadCount = 0;
	int32 CpuThreadCount = 0;
	int32 GpuThreadRows = 0;
	int32 GameFrameCount = 0;
	int32 RenderFrameCount = 0;
	int32 WarningCount = 0;
	int32 TimerCount = 0;
	int32 GpuQueueCount = 0;
	int32 TimingEventCount = 0;
	int32 TimingEventFrameCoverage = 0;
	constexpr int32 TimingEventFrameLimit = 10;
	TArray<TSharedPtr<FJsonValue>> Hotspots;
	TArray<TSharedPtr<FJsonValue>> GameFrames;
	TArray<TSharedPtr<FJsonValue>> RenderFrames;

	{
		TraceServices::FAnalysisSessionReadScope Scope(*Session);
		const TraceServices::IThreadProvider& ThreadProvider = TraceServices::ReadThreadProvider(*Session);
		const TraceServices::IFrameProvider& FrameProvider = TraceServices::ReadFrameProvider(*Session);
		const TraceServices::ILogProvider& LogProvider = TraceServices::ReadLogProvider(*Session);
		const TraceServices::ITimingProfilerProvider* TimingProvider = TraceServices::ReadTimingProfilerProvider(*Session);

		RootObject->SetStringField(TEXT("trace_name"), Session->GetName());
		RootObject->SetNumberField(TEXT("trace_id"), Session->GetTraceId());
		RootObject->SetBoolField(TEXT("analysis_completed"), Session->IsAnalysisComplete());
		RootObject->SetNumberField(TEXT("duration_seconds"), Session->GetDurationSeconds());
		GameFrameCount = static_cast<int32>(FrameProvider.GetFrameCount(ETraceFrameType::TraceFrameType_Game));
		RenderFrameCount = static_cast<int32>(FrameProvider.GetFrameCount(ETraceFrameType::TraceFrameType_Rendering));
		RootObject->SetNumberField(TEXT("game_frame_count"), static_cast<double>(GameFrameCount));
		RootObject->SetNumberField(TEXT("render_frame_count"), static_cast<double>(RenderFrameCount));
		FrameProvider.EnumerateFrames(ETraceFrameType::TraceFrameType_Game, uint64(0), static_cast<uint64>(GameFrameCount), [&GameFrames](const TraceServices::FFrame& Frame)
		{
			if (IsFiniteFrame(Frame))
			{
				GameFrames.Add(MakeShared<FJsonValueObject>(MakeFrameObject(Frame)));
			}
		});
		FrameProvider.EnumerateFrames(ETraceFrameType::TraceFrameType_Rendering, uint64(0), static_cast<uint64>(RenderFrameCount), [&RenderFrames](const TraceServices::FFrame& Frame)
		{
			if (IsFiniteFrame(Frame))
			{
				RenderFrames.Add(MakeShared<FJsonValueObject>(MakeFrameObject(Frame)));
			}
		});
		RootObject->SetArrayField(TEXT("game_frames"), GameFrames);
		RootObject->SetArrayField(TEXT("render_frames"), RenderFrames);

		TArray<TSharedPtr<FJsonValue>> Threads;
		ThreadProvider.EnumerateThreads([&Threads, &GpuThreadRows, &CpuThreadCount](const TraceServices::FThreadInfo& Thread)
		{
			Threads.Add(MakeShared<FJsonValueObject>(MakeThreadObject(Thread)));
			if (Thread.GroupName && FCString::Strcmp(Thread.GroupName, TEXT("GPU")) == 0)
			{
				++GpuThreadRows;
			}
			else
			{
				++CpuThreadCount;
			}
		});
		RootObject->SetArrayField(TEXT("threads"), Threads);
		ThreadCount = Threads.Num();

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
		WarningCount = Warnings.Num();

		if (TimingProvider)
		{
			TArray<TSharedPtr<FJsonValue>> TimerCatalog;
			TMap<uint32, const TraceServices::FTimingProfilerTimer*> TimerLookup;
			TimingProvider->ReadTimers([&TimerCount, &TimerCatalog, &TimerLookup](const TraceServices::ITimingProfilerTimerReader& Reader)
			{
				TimerCount = static_cast<int32>(Reader.GetTimerCount());
				for (uint32 TimerIndex = 0; TimerIndex < static_cast<uint32>(TimerCount); ++TimerIndex)
				{
					if (const TraceServices::FTimingProfilerTimer* Timer = Reader.GetTimer(TimerIndex))
					{
						TimerLookup.Add(Timer->Id, Timer);
						TimerCatalog.Add(MakeShared<FJsonValueObject>(MakeTimerObject(*Timer)));
					}
				}
			});
			RootObject->SetNumberField(TEXT("timer_count"), static_cast<double>(TimerCount));
			RootObject->SetArrayField(TEXT("timers"), TimerCatalog);

			TArray<TSharedPtr<FJsonValue>> GpuQueues;
			if (TimingProvider->HasGpuTiming())
			{
				TimingProvider->EnumerateGpuQueues([&GpuQueues](const TraceServices::FGpuQueueInfo& Queue)
				{
					GpuQueues.Add(MakeShared<FJsonValueObject>(MakeGpuQueueObject(Queue)));
				});
			}
			RootObject->SetArrayField(TEXT("gpu_queues"), GpuQueues);
			GpuQueueCount = GpuQueues.Num();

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

			constexpr int32 TimingEventLimit = 12000;
			constexpr int32 TimingEventsPerFrameLimit = 1200;
			TArray<FSlowFrameRange> SlowGameFrames;
			FrameProvider.EnumerateFrames(ETraceFrameType::TraceFrameType_Game, uint64(0), static_cast<uint64>(GameFrameCount), [&SlowGameFrames](const TraceServices::FFrame& Frame)
			{
				AppendSlowFrameCandidate(SlowGameFrames, Frame, TimingEventFrameLimit);
			});

			TArray<TSharedPtr<FJsonValue>> TimingEvents;
			if (SlowGameFrames.Num() > 0 && TimingProvider->HasCpuTiming())
			{
				for (const FSlowFrameRange& SlowFrame : SlowGameFrames)
				{
					if (TimingEvents.Num() >= TimingEventLimit)
					{
						break;
					}

					int32 FrameEventCount = 0;
					ThreadProvider.EnumerateThreads([&](const TraceServices::FThreadInfo& Thread)
					{
						if (TimingEvents.Num() >= TimingEventLimit || FrameEventCount >= TimingEventsPerFrameLimit)
						{
							return;
						}

						uint32 TimelineIndex = 0;
						if (!TimingProvider->GetCpuThreadTimelineIndex(Thread.Id, TimelineIndex))
						{
							return;
						}

						TimingProvider->ReadTimeline(TimelineIndex, [&](const TraceServices::ITimingProfilerProvider::Timeline& Timeline)
						{
							Timeline.EnumerateEvents(SlowFrame.StartTime, SlowFrame.EndTime, [&](double EventStartTime, double EventEndTime, uint32 Depth, const TraceServices::FTimingProfilerEvent& Event)
							{
								if (TimingEvents.Num() >= TimingEventLimit || FrameEventCount >= TimingEventsPerFrameLimit)
								{
									return TraceServices::EEventEnumerate::Stop;
								}

								const TraceServices::FTimingProfilerTimer* Timer = TimerLookup.FindRef(Event.TimerIndex);
								TSharedPtr<FJsonObject> EventObject = MakeShared<FJsonObject>();
								EventObject->SetNumberField(TEXT("thread_id"), Thread.Id);
								EventObject->SetNumberField(TEXT("timer_id"), Event.TimerIndex);
								EventObject->SetNumberField(TEXT("start_time"), EventStartTime);
								EventObject->SetNumberField(TEXT("end_time"), EventEndTime);
								EventObject->SetNumberField(TEXT("duration"), EventEndTime - EventStartTime);
								EventObject->SetNumberField(TEXT("depth"), Depth);
								EventObject->SetNumberField(TEXT("frame_index"), static_cast<double>(SlowFrame.FrameIndex));
								EventObject->SetStringField(TEXT("thread_name"), Thread.Name ? Thread.Name : TEXT(""));
								EventObject->SetStringField(TEXT("timer_name"), Timer && Timer->Name ? Timer->Name : TEXT(""));
								TimingEvents.Add(MakeShared<FJsonValueObject>(EventObject));
								++FrameEventCount;
								return TraceServices::EEventEnumerate::Continue;
							});
						});
					});
				}
			}
			RootObject->SetArrayField(TEXT("timing_events"), TimingEvents);
			TimingEventCount = TimingEvents.Num();
			TSet<uint64> CoveredFrameIndices;
			for (const TSharedPtr<FJsonValue>& EventValue : TimingEvents)
			{
				if (EventValue.IsValid())
				{
					const TSharedPtr<FJsonObject> EventObject = EventValue->AsObject();
					double FrameIndexValue = 0.0;
					if (EventObject.IsValid() && EventObject->TryGetNumberField(TEXT("frame_index"), FrameIndexValue))
					{
						CoveredFrameIndices.Add(static_cast<uint64>(FrameIndexValue));
					}
				}
			}
			TimingEventFrameCoverage = CoveredFrameIndices.Num();
		}

		MetadataObject = BuildMetadataObject(
			Options,
			*Session,
			ThreadCount,
			CpuThreadCount,
			GpuThreadRows,
			TimerCount,
			GameFrameCount,
			RenderFrameCount,
			TimingEventCount,
			TimingEventFrameCoverage,
			TimingEventFrameLimit,
			WarningCount,
			GpuQueueCount,
			Hotspots);
	}

	IPlatformFile& PlatformFile = FPlatformFileManager::Get().GetPlatformFile();
	PlatformFile.CreateDirectoryTree(*Options.OutputDirectory);

	const FString OutputPath = FPaths::Combine(Options.OutputDirectory, TEXT("trace_summary.json"));
	if (!SaveJson(OutputPath, RootObject))
	{
		UE_LOG(LogTraceExtractCommandlet, Error, TEXT("Failed to write %s"), *OutputPath);
		return 4;
	}

	const FString MetadataPath = FPaths::Combine(Options.OutputDirectory, TEXT("trace_metadata.json"));
	if (!SaveJson(MetadataPath, MetadataObject))
	{
		UE_LOG(LogTraceExtractCommandlet, Error, TEXT("Failed to write %s"), *MetadataPath);
		return 5;
	}

	UE_LOG(LogTraceExtractCommandlet, Display, TEXT("Wrote trace summary to %s"), *OutputPath);
	UE_LOG(LogTraceExtractCommandlet, Display, TEXT("Wrote trace metadata to %s"), *MetadataPath);
	return 0;
}

} // namespace MCPHiveTrace

UTraceExtractCommandlet::UTraceExtractCommandlet()
{
	IsClient = false;
	IsEditor = true;
	IsServer = false;
	LogToConsole = true;
	ShowErrorCount = true;
}

int32 UTraceExtractCommandlet::Main(const FString& Params)
{
	using namespace MCPHiveTrace;

	FExtractOptions Options;
	FString Error;
	if (!ParseOptions(Params, Options, Error))
	{
		UE_LOG(LogTraceExtractCommandlet, Error, TEXT("%s"), *Error);
		UE_LOG(LogTraceExtractCommandlet, Display, TEXT("Usage: -run=TraceExtract -input=<trace.utrace> -outdir=<dir> [-metadataonly]"));
		return 1;
	}

	return ExtractTrace(Options);
}
