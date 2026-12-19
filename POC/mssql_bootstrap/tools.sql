CREATE TABLE mse.AnalysisRun (
    run_id char(64) NOT NULL PRIMARY KEY,
    profile nvarchar(128) NOT NULL,
    mode varchar(32) NOT NULL,
    target nvarchar(128) NULL,
    window_name varchar(32) NOT NULL,
    business_date date NOT NULL,
    status varchar(32) NOT NULL,
    result varchar(64) NULL,
    report_path nvarchar(1024) NULL,
    started_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    completed_at datetime2 NULL
)
GO
CREATE TABLE mse.FeedVersion (
    run_id char(64) NOT NULL REFERENCES mse.AnalysisRun(run_id),
    feed nvarchar(128) NOT NULL,
    batch nvarchar(128) NOT NULL,
    revision nvarchar(128) NOT NULL,
    filter_version nvarchar(128) NULL,
    static_version nvarchar(128) NULL,
    cutoff datetime2 NOT NULL,
    completed_at datetime2 NOT NULL,
    PRIMARY KEY (run_id, feed)
)
GO
CREATE TABLE mse.RegressionFinding (
    run_id char(64) NOT NULL REFERENCES mse.AnalysisRun(run_id),
    category varchar(64) NOT NULL,
    field_name nvarchar(128) NOT NULL,
    finding_count bigint NOT NULL CHECK (finding_count >= 0),
    PRIMARY KEY (run_id, category, field_name)
)
GO
CREATE TABLE mse.DiscoveryCandidate (
    run_id char(64) NOT NULL REFERENCES mse.AnalysisRun(run_id),
    candidate_rank int NOT NULL CHECK (candidate_rank > 0),
    field_name nvarchar(128) NOT NULL,
    transform_name nvarchar(128) NULL,
    coverage decimal(12,10) NOT NULL CHECK (coverage BETWEEN 0 AND 1),
    PRIMARY KEY (run_id, candidate_rank)
)
