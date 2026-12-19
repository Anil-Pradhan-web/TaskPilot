import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { getApiErrorMessage, getPipelineStatus, runPipeline } from '../services/api';
import { PIPELINE_STAGES } from '../constants/pipelineStages';

const PipelineContext = createContext(null);

const STAGE_TICK_MS = 450;
const POLL_INTERVAL_MS = 400;
const POLL_TIMEOUT_MS = 30000;
const MAX_POLL_ERRORS = 5;
const SUCCESS_DISMISS_MS = 1700;
const NOTICE_DISMISS_MS = 9000;

export function PipelineProvider({ children }) {
  const [liveRun, setLiveRun] = useState(null);
  const [overlayVisible, setOverlayVisible] = useState(false);
  const [notice, setNotice] = useState(null);
  const [completionTick, setCompletionTick] = useState(0);

  const runRef = useRef(null);
  const runningRef = useRef(false);
  const mountedRef = useRef(true);
  const timersRef = useRef({
    stage: null,
    poll: null,
    timeout: null,
    dismiss: null,
    notice: null,
  });

  const clearAllTimers = useCallback(() => {
    const timers = timersRef.current;
    if (timers.stage) clearInterval(timers.stage);
    if (timers.poll) clearInterval(timers.poll);
    if (timers.timeout) clearTimeout(timers.timeout);
    if (timers.dismiss) clearTimeout(timers.dismiss);
    if (timers.notice) clearTimeout(timers.notice);
    timersRef.current = {
      stage: null,
      poll: null,
      timeout: null,
      dismiss: null,
      notice: null,
    };
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      clearAllTimers();
      runRef.current = null;
      runningRef.current = false;
    };
  }, [clearAllTimers]);

  const scheduleNoticeClear = useCallback((run) => {
    if (timersRef.current.notice) clearTimeout(timersRef.current.notice);
    timersRef.current.notice = setTimeout(() => {
      if (mountedRef.current && runRef.current === run) {
        setNotice(null);
      }
    }, NOTICE_DISMISS_MS);
  }, []);

  const startPipeline = useCallback(async () => {
    if (runningRef.current) return;

    clearAllTimers();
    runningRef.current = true;

    const startedAt = new Date().toISOString();
    const run = {
      runId: null,
      displayIndex: 0,
      completedAgents: [],
      backendDone: false,
      finished: false,
      pollErrors: 0,
      polling: false,
      startedAt,
    };
    runRef.current = run;

    const publishRunning = (patch = {}) => {
      if (!mountedRef.current || runRef.current !== run) return;
      setLiveRun({
        run_id: run.runId,
        status: 'running',
        current_agent: PIPELINE_STAGES[run.displayIndex]?.key ?? null,
        agents_completed: [...run.completedAgents],
        started_at: run.startedAt,
        completed_at: null,
        error: null,
        ...patch,
      });
    };

    const finalizeCompleted = () => {
      if (run.finished) return;
      run.finished = true;
      clearAllTimers();
      runningRef.current = false;

      if (!mountedRef.current || runRef.current !== run) return;

      setLiveRun({
        run_id: run.runId,
        status: 'completed',
        current_agent: null,
        agents_completed: PIPELINE_STAGES.map((stage) => stage.key),
        started_at: run.startedAt,
        completed_at: new Date().toISOString(),
        error: null,
      });
      setNotice({
        type: 'success',
        message: 'Pipeline execution completed successfully.',
      });
      setCompletionTick((tick) => tick + 1);
      scheduleNoticeClear(run);

      timersRef.current.dismiss = setTimeout(() => {
        if (!mountedRef.current || runRef.current !== run) return;
        setOverlayVisible(false);
        setLiveRun(null);
        runRef.current = null;
      }, SUCCESS_DISMISS_MS);
    };

    const failRun = (message, failedAgentKey = null) => {
      if (run.finished) return;
      run.finished = true;
      clearAllTimers();
      runningRef.current = false;

      if (!mountedRef.current || runRef.current !== run) return;

      const fallbackIndex = Math.min(run.displayIndex, PIPELINE_STAGES.length - 1);
      const failedKey =
        failedAgentKey && PIPELINE_STAGES.some((stage) => stage.key === failedAgentKey)
          ? failedAgentKey
          : PIPELINE_STAGES[fallbackIndex].key;
      const failedIndex = Math.max(
        0,
        PIPELINE_STAGES.findIndex((stage) => stage.key === failedKey)
      );
      const completedBefore = PIPELINE_STAGES.slice(0, failedIndex).map((stage) => stage.key);

      setLiveRun({
        run_id: run.runId,
        status: 'failed',
        current_agent: failedKey,
        agents_completed: completedBefore,
        started_at: run.startedAt,
        completed_at: new Date().toISOString(),
        error: message,
      });
      setNotice({ type: 'error', message });
      scheduleNoticeClear(run);
    };

    const pollStatus = async () => {
      if (!run.runId || run.finished || run.polling) return;
      run.polling = true;
      try {
        const res = await getPipelineStatus(run.runId);
        const info = res?.data || {};
        if (run.finished || runRef.current !== run || !mountedRef.current) return;

        run.pollErrors = 0;
        if (info.status === 'completed') {
          run.backendDone = true;
          if (run.displayIndex >= PIPELINE_STAGES.length - 1) {
            finalizeCompleted();
          }
        } else if (info.status === 'failed') {
          failRun(info.error || 'Pipeline execution failed.', info.current_agent);
        }
      } catch (err) {
        run.pollErrors += 1;
        if (run.pollErrors >= MAX_POLL_ERRORS) {
          failRun('Lost connection while tracking pipeline progress. Please check the backend and try again.');
        }
      } finally {
        run.polling = false;
      }
    };

    setOverlayVisible(true);
    setNotice(null);
    setLiveRun({
      run_id: null,
      status: 'running',
      current_agent: PIPELINE_STAGES[0].key,
      agents_completed: [],
      started_at: startedAt,
      completed_at: null,
      error: null,
    });

    // Keep every stage visible long enough to read, even though the backend finishes fast.
    timersRef.current.stage = setInterval(() => {
      if (run.finished || runRef.current !== run || !mountedRef.current) return;

      if (run.displayIndex >= PIPELINE_STAGES.length - 1) {
        if (run.backendDone) finalizeCompleted();
        return;
      }

      run.completedAgents = [
        ...run.completedAgents,
        PIPELINE_STAGES[run.displayIndex].key,
      ];
      run.displayIndex += 1;
      publishRunning();
    }, STAGE_TICK_MS);

    try {
      const res = await runPipeline();
      const data = res?.data || {};
      if (run.finished || runRef.current !== run || !mountedRef.current) return;

      if (!data?.run_id) {
        failRun('Pipeline started but no run ID was returned.');
        return;
      }

      run.runId = data.run_id;
      publishRunning({ run_id: run.runId });

      timersRef.current.timeout = setTimeout(() => {
        if (!run.finished && runRef.current === run) {
          failRun('Pipeline timed out while waiting for completion.');
        }
      }, POLL_TIMEOUT_MS);

      pollStatus();
      timersRef.current.poll = setInterval(pollStatus, POLL_INTERVAL_MS);
    } catch (err) {
      failRun(getApiErrorMessage(err));
    }
  }, [clearAllTimers, scheduleNoticeClear]);

  const dismissOverlay = useCallback(() => {
    if (timersRef.current.dismiss) {
      clearTimeout(timersRef.current.dismiss);
      timersRef.current.dismiss = null;
    }
    setOverlayVisible(false);
    if (!runningRef.current) {
      runRef.current = null;
      setLiveRun(null);
    }
  }, []);

  // Used when a backend action outside the global Sync Tasks flow updates workspace data
  // (for example, Incident Desk injection runs the incremental pipeline synchronously).
  const notifyWorkspaceChanged = useCallback((message = 'Workspace updated.') => {
    setCompletionTick((tick) => tick + 1);
    if (runningRef.current) return;
    if (timersRef.current.notice) clearTimeout(timersRef.current.notice);
    const externalNotice = { type: 'success', message };
    setNotice(externalNotice);
    timersRef.current.notice = setTimeout(() => {
      if (!mountedRef.current) return;
      setNotice((current) => (current === externalNotice ? null : current));
    }, NOTICE_DISMISS_MS);
  }, []);

  const isRunning = liveRun?.status === 'running';

  const value = useMemo(
    () => ({
      liveRun,
      isRunning,
      overlayVisible,
      notice,
      completionTick,
      startPipeline,
      dismissOverlay,
      notifyWorkspaceChanged,
    }),
    [
      liveRun,
      isRunning,
      overlayVisible,
      notice,
      completionTick,
      startPipeline,
      dismissOverlay,
      notifyWorkspaceChanged,
    ]
  );

  return <PipelineContext.Provider value={value}>{children}</PipelineContext.Provider>;
}

export function usePipeline() {
  const context = useContext(PipelineContext);
  if (!context) {
    throw new Error('usePipeline must be used within a PipelineProvider');
  }
  return context;
}
