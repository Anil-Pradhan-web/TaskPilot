// Mirrors backend workload rules in router_7_tasks.py and agent_5_prioritization_service.py.
export const WORKLOAD_LIMITS = Object.freeze({
  maxOpenTasks: 3,
  maxEstimatedHours: 10,
});

export function isWorkloadOverloaded(openTasks = 0, estimatedHours = 0) {
  return (
    Number(openTasks || 0) > WORKLOAD_LIMITS.maxOpenTasks ||
    Number(estimatedHours || 0) > WORKLOAD_LIMITS.maxEstimatedHours
  );
}
