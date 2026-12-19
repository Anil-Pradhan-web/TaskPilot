import { getPlan, getPlansList } from '../services/api';
import { getTodayStr } from './date';

/**
 * Prefer today's plan; if it does not exist, fall back to the most recent planned date.
 */
export async function resolveTodayOrLatestPlan(referenceDate = getTodayStr()) {
  try {
    const todayRes = await getPlan(referenceDate);
    const todayPlan = todayRes?.data;
    if (todayPlan && !todayPlan.not_found) {
      return { plan: todayPlan, date: referenceDate, isFallback: false };
    }
  } catch (err) {
    if (err?.status && err.status !== 404) throw err;
  }

  const listRes = await getPlansList();
  const dates = [...(listRes?.data || [])].filter(Boolean).sort();
  if (dates.length === 0) {
    return { plan: null, date: null, isFallback: false };
  }

  const latestDate = dates[dates.length - 1];
  const latestRes = await getPlan(latestDate);
  const latestPlan = latestRes?.data && !latestRes.data.not_found ? latestRes.data : null;
  return {
    plan: latestPlan,
    date: latestPlan ? latestDate : null,
    isFallback: Boolean(latestPlan) && latestDate !== referenceDate,
  };
}
