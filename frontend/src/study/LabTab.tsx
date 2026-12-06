import { LabPanel } from "@/lab/LabPanel";
import { EmptyState } from "@/components/ui/empty-state";
import { FlaskConical } from "lucide-react";
import type { StudyTabProps } from "./StudyScreen";

export function LabTab({ studyId, status, go }: StudyTabProps) {
  if (status !== "CLASSIFIED") {
    return (
      <EmptyState icon={FlaskConical} title="The Lab opens when the comparison is finished">
        Then you can try other values for the settings the paper leaves out and see what changes.
      </EmptyState>
    );
  }
  return <LabPanel studyId={studyId} onCode={(impl) => go("code", { impl })} />;
}
