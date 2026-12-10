import { Construction } from "lucide-react";
import { useTranslation } from "react-i18next";

import { EmptyState, PageHeader } from "@/components/ui/misc";
import type { AppModule } from "@/lib/modules";

export function PlannedPage({ module }: { module: AppModule }) {
  const { t } = useTranslation();
  const name = t(`nav.${module.id}` as "nav.overview");
  const needsGoogle = (module.phase ?? 0) >= 2 && module.id !== "clickFraud";
  return (
    <>
      <PageHeader title={name} subtitle={t("common.phase", { n: module.phase })} />
      <div className="mx-6 rounded-lg border border-dashed border-border-strong bg-surface">
        <EmptyState
          icon={<Construction />}
          title={t("planned.title", { name })}
          body={`${t("planned.body", { phase: module.phase })}${needsGoogle ? ` ${t("planned.dependsOnGoogle")}` : ""}`}
        />
      </div>
    </>
  );
}
