// SMP 현황 API(be GET /api/smp/overview, contracts/api/openapi.json). 목업/실제 전환은 queries.js 와 같은 VITE_USE_MOCK.
import { ApiError, request } from "./client.js";
import { sleep } from "./mock.js";
import { mockSmpOverview } from "./mockSmp.js";
import { IS_MOCK } from "./queries.js";

// start·end 를 비우면 be 가 최근 완료월로 정한다(끝만 주면 그 달 1일부터). 응답 request 에 실제 기간이 온다.
export async function fetchSmpOverview({ smpKind, start, end, facilityIds, publicUntil }) {
  if (IS_MOCK) {
    await sleep(250);
    return mockSmpOverview({ smpKind, start, end, publicUntil });
  }
  try {
    return await request("GET", "/smp/overview", { query: { smp_kind: smpKind, start, end, facility_ids: facilityIds } });
  } catch (e) {
    if (e instanceof ApiError && [404, 405, 501].includes(e.status)) throw new ApiError(e.status, "not_implemented", "SMP 현황 API 준비 중");
    throw e;
  }
}
