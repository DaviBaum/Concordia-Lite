import { useEffect, useState } from "react";
import { fetchLiveRunJob, fetchRunBundle, generateRunReports, recomputeRandomCandidate, startBoundedLiveRun } from "../data/api";
import type { LiveChallenge, LiveRunJob, PortableRunBundle, RandomRecomputeResult, ReportGenerationResult } from "../types";
import { shortId } from "../utils/format";

const isActive = (job?: LiveRunJob): boolean => job?.state === "queued" || job?.state === "running";

const liveChallenges: Array<{ value: LiveChallenge; label: string }> = [
  { value: "lock_original_shaft", label: "Lock original service shaft" },
  { value: "prohibit_equipment", label: "Prohibit one equipment option" },
  { value: "additional_clearance", label: "Require additional clearance" },
  { value: "prohibit_catalog", label: "Prohibit one catalog option" },
];

export function RunActions({ runId, onLoadBundle }: { runId: string; onLoadBundle: (bundle: PortableRunBundle) => void }) {
  const [job, setJob] = useState<LiveRunJob>();
  const [challenge, setChallenge] = useState<LiveChallenge>("lock_original_shaft");
  const [liveError, setLiveError] = useState<string>();
  const [loadingCompletedRun, setLoadingCompletedRun] = useState(false);
  const [report, setReport] = useState<ReportGenerationResult>();
  const [reportBusy, setReportBusy] = useState(false);
  const [reportError, setReportError] = useState<string>();
  const [randomResult, setRandomResult] = useState<RandomRecomputeResult>();
  const [randomBusy, setRandomBusy] = useState(false);
  const [randomError, setRandomError] = useState<string>();

  useEffect(() => {
    setReport(undefined);
    setReportError(undefined);
    setRandomResult(undefined);
    setRandomError(undefined);
  }, [runId]);

  useEffect(() => {
    if (!job || !isActive(job)) return;
    const controller = new AbortController();
    let timer = 0;
    let active = true;
    const poll = async () => {
      try {
        const next = await fetchLiveRunJob(job.job_id, controller.signal);
        if (!active) return;
        setJob(next);
        if (next.state === "completed") {
          if (!next.run_id || !next.bundle_url) throw new Error("Completed live job omitted its run bundle identity");
          setLoadingCompletedRun(true);
          const bundle = await fetchRunBundle({
            run_id: next.run_id,
            state: "completed",
            bundle_url: next.bundle_url,
          }, controller.signal);
          if (active) setLoadingCompletedRun(false);
          if (active) onLoadBundle(bundle);
          return;
        }
        if (next.state === "failed") {
          setLiveError(`${next.error_type ? `${next.error_type}: ` : ""}${next.error ?? "The live run failed without an error detail."}`);
          return;
        }
        timer = window.setTimeout(poll, 750);
      } catch (error) {
        if (!active || (error instanceof DOMException && error.name === "AbortError")) return;
        setLoadingCompletedRun(false);
        setLiveError(error instanceof Error ? error.message : "Live-run status could not be read");
      }
    };
    timer = window.setTimeout(poll, 350);
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [job?.job_id, onLoadBundle]);

  const startLive = async () => {
    setLiveError(undefined);
    setLoadingCompletedRun(false);
    try {
      setJob(await startBoundedLiveRun(challenge));
    } catch (error) {
      setLiveError(error instanceof Error ? error.message : "The bounded live run could not be started");
    }
  };

  const createReports = async () => {
    setReportBusy(true);
    setReportError(undefined);
    try {
      setReport(await generateRunReports(runId));
    } catch (error) {
      setReportError(error instanceof Error ? error.message : "The report endpoint failed");
    } finally {
      setReportBusy(false);
    }
  };

  const recomputeRandom = async () => {
    setRandomBusy(true);
    setRandomError(undefined);
    setRandomResult(undefined);
    try {
      setRandomResult(await recomputeRandomCandidate(runId));
    } catch (error) {
      setRandomError(error instanceof Error ? error.message : "The isolated duplicate recomputation failed");
    } finally {
      setRandomBusy(false);
    }
  };

  return (
    <section className="run-actions panel" aria-label="API run actions">
      <div className="run-action">
        <div className="run-action__copy">
          <span className="eyebrow">Bounded background recomputation</span>
          <h2>Run one observer-selected challenge</h2>
          <p>POST starts one fresh smoke search with seed 20260816 and a disconnected cache. This UI polls job status, then replays the completed bundle; it does not stream live search events.</p>
        </div>
        <label className="control"><span>Bounded challenge</span><select value={challenge} onChange={(event) => setChallenge(event.target.value as LiveChallenge)} disabled={isActive(job) || loadingCompletedRun}>{liveChallenges.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
        <button className="primary-button" type="button" onClick={startLive} disabled={isActive(job) || loadingCompletedRun}>
          {loadingCompletedRun ? "Loading completed replay..." : isActive(job) ? `${job?.state}...` : "Start background recomputation"}
        </button>
        <div className="run-action__status" aria-live="polite">
          {job ? (
            <>
              <span className={`job-state job-state--${job.state}`}><i />{job.state}</span>
              <span>Job {shortId(job.job_id, 18)}</span>
              <span>Cache use: {job.cache_use ?? "not reported"}</span>
              <span>Cache connection: {job.disconnect_cache === true ? "disconnected" : job.disconnect_cache === false ? "connected" : "not reported"}</span>
              {job.recorded_wall_time_s !== undefined && <span>Measured wall time: {job.recorded_wall_time_s.toFixed(2)} s</span>}
            </>
          ) : <span>Not started - cache status will come from the API response.</span>}
        </div>
        {liveError && <div className="run-action__error" role="alert">{liveError}</div>}
      </div>

      <div className="run-action run-action--random">
        <div className="run-action__copy">
          <span className="eyebrow">Fresh isolated duplicate</span>
          <h2>Recompute one random stored candidate</h2>
          <p>The API uses OS randomness to choose one stored candidate and reruns the isolated verifier with no cache. This diagnostic is not F3 verification and is not persisted.</p>
        </div>
        <button className="secondary-button" type="button" onClick={recomputeRandom} disabled={randomBusy}>
          {randomBusy ? "Recomputing candidate..." : "Recompute random stored candidate"}
        </button>
        <div className="run-action__status" aria-live="polite">
          {randomResult ? (
            <>
              <span>Chosen candidate: <code>{randomResult.candidate_id}</code></span>
              <span>Recomputed status: {randomResult.status}</span>
              <span>Cache use: {randomResult.cache_use}</span>
              <span>F3: {randomResult.fidelity_3 ? "yes" : "no"}</span>
              <span>Persisted: {randomResult.persisted ? "yes" : "no"}</span>
            </>
          ) : <span>Not run - the API will report the randomly chosen candidate and fresh verifier status.</span>}
        </div>
        {randomError && <div className="run-action__error" role="alert">{randomError}</div>}
      </div>

      <div className="run-action run-action--reports">
        <div className="run-action__copy">
          <span className="eyebrow">Stored-evidence reports</span>
          <h2>Generate or recover this run's reports</h2>
          <p>The API creates reports only from stored bundle fields and reuses a complete set only after its report manifest, hashes, and sizes validate.</p>
        </div>
        <button className="secondary-button" type="button" onClick={createReports} disabled={reportBusy}>
          {reportBusy ? "Preparing reports..." : "Generate reports"}
        </button>
        {report && (
          <div className="report-downloads" aria-live="polite">
            <span>{report.status === "existing" ? "Existing report set" : report.status === "created" ? "Report set created" : "Report status unknown"}{report.report_hash ? ` - ${shortId(report.report_hash, 16)}` : " - hash not reported"}</span>
            <nav aria-label="Report downloads">
              {report.artifacts.html && <a href={report.artifacts.html} target="_blank" rel="noreferrer" download>HTML report</a>}
              {report.artifacts.pdf && <a href={report.artifacts.pdf} target="_blank" rel="noreferrer" download>PDF evidence</a>}
              {report.artifacts.claim_ledger && <a href={report.artifacts.claim_ledger} target="_blank" rel="noreferrer" download>Claim ledger</a>}
              {report.artifacts.report_artifacts && <a href={report.artifacts.report_artifacts} target="_blank" rel="noreferrer" download>Integrity manifest</a>}
            </nav>
          </div>
        )}
        {reportError && <div className="run-action__error" role="alert">{reportError}</div>}
      </div>
    </section>
  );
}
