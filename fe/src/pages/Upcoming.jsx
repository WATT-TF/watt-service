// 메뉴만 먼저 열어 둔 화면. 목업 값을 실제처럼 보이지 않게 안내만 둔다.
const TEXT = {
  alarms: { title: "알림", body: "알림 목록·상세·이 알림으로 질문하기(P3-F02)를 만들 예정이에요. 처리 상태·담당자 기록은 만들지 않아요." },
  reports: { title: "운영보고서", body: "주간 팀내·월간 운영진 운영보고서의 만들기·목록·보기·PDF(P3-B02) 화면을 만들 예정이에요." },
};

export default function Upcoming({ kind }) {
  const t = TEXT[kind];
  return (
    <div className="h-home">
      <section className="h-card h-upcoming">
        <h1>{t.title}</h1>
        <p className="h-muted">화면 준비 중</p>
        <p>{t.body}</p>
      </section>
    </div>
  );
}
