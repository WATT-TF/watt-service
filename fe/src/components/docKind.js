import { Bell, FileText, MessageSquareText } from "lucide-react";

// 보관함 문서 구분: 형식(format)·분류(category)·보고서 종류(report_kind)로 정한다.
export function docKind(doc) {
  if (doc.format === "report") {
    const label = doc.report_kind === "weekly" ? "주간 보고서" : doc.report_kind === "monthly" ? "월간 보고서" : "운영보고서";
    return { label, Icon: FileText };
  }
  if (doc.category === "alarm") return { label: "알림 스크랩", Icon: Bell };
  return { label: "질문 스크랩", Icon: MessageSquareText };
}
