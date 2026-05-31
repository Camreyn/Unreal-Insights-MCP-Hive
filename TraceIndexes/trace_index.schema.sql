CREATE TABLE IF NOT EXISTS trace_info (
    trace_id TEXT PRIMARY KEY,
    trace_name TEXT NOT NULL,
    source_utrace_path TEXT NOT NULL,
    source_sha256 TEXT,
    engine_version TEXT,
    trace_duration_seconds REAL,
    cpu_thread_count INTEGER,
    gpu_queue_count INTEGER,
    timer_count INTEGER,
    frame_count INTEGER,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trace_metadata (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS threads (
    thread_id INTEGER NOT NULL,
    name TEXT,
    group_name TEXT,
    PRIMARY KEY (thread_id)
);

CREATE TABLE IF NOT EXISTS gpu_queues (
    queue_id INTEGER NOT NULL,
    gpu_index INTEGER,
    queue_index INTEGER,
    queue_type INTEGER,
    name TEXT,
    display_name TEXT,
    PRIMARY KEY (queue_id)
);

CREATE TABLE IF NOT EXISTS timers (
    timer_id INTEGER NOT NULL,
    timer_type TEXT,
    name TEXT,
    source_file TEXT,
    source_line INTEGER,
    PRIMARY KEY (timer_id)
);

CREATE TABLE IF NOT EXISTS timer_stats (
    timer_id INTEGER NOT NULL,
    instance_count INTEGER,
    total_inclusive_time REAL,
    average_inclusive_time REAL,
    max_inclusive_time REAL,
    total_exclusive_time REAL,
    average_exclusive_time REAL,
    max_exclusive_time REAL,
    FOREIGN KEY (timer_id) REFERENCES timers(timer_id)
);

CREATE TABLE IF NOT EXISTS frames (
    frame_type TEXT NOT NULL,
    frame_index INTEGER NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    duration REAL NOT NULL,
    PRIMARY KEY (frame_type, frame_index)
);

CREATE TABLE IF NOT EXISTS log_messages (
    message_index INTEGER NOT NULL,
    time_seconds REAL NOT NULL,
    category TEXT,
    verbosity TEXT,
    source_file TEXT,
    source_line INTEGER,
    message TEXT,
    PRIMARY KEY (message_index)
);

CREATE TABLE IF NOT EXISTS timing_events (
    thread_id INTEGER NOT NULL,
    timer_id INTEGER NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    duration REAL NOT NULL,
    depth INTEGER,
    frame_index INTEGER
);

CREATE INDEX IF NOT EXISTS idx_frames_duration ON frames(duration DESC);
CREATE INDEX IF NOT EXISTS idx_frames_type_index ON frames(frame_type, frame_index);
CREATE INDEX IF NOT EXISTS idx_log_messages_time ON log_messages(time_seconds);
CREATE INDEX IF NOT EXISTS idx_timing_events_frame_duration ON timing_events(frame_index, duration DESC);
CREATE INDEX IF NOT EXISTS idx_timing_events_timer_time ON timing_events(timer_id, start_time);
CREATE INDEX IF NOT EXISTS idx_timing_events_thread_time ON timing_events(thread_id, start_time);
