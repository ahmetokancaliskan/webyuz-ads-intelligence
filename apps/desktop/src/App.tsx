import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createHashRouter, RouterProvider } from "react-router";

import { AppShell } from "@/components/layout/AppShell";
import { BackendGate } from "@/components/layout/BackendGate";
import { TooltipProvider } from "@/components/ui/overlay";
import { ApiError } from "@/lib/api";
import { MODULES } from "@/lib/modules";
import { AdsPage } from "@/pages/Ads";
import { AIAssistantPage } from "@/pages/AIAssistant";
import { AuditCenterPage } from "@/pages/AuditCenter";
import { BudgetPage } from "@/pages/Budget";
import { CampaignsPage } from "@/pages/Campaigns";
import { ClickFraudPage } from "@/pages/ClickFraud";
import { ClientsPage } from "@/pages/Clients";
import { ConversionsPage } from "@/pages/Conversions";
import { GoogleAccountsPage } from "@/pages/GoogleAccounts";
import { HistoryPage } from "@/pages/History";
import { KeywordsPage } from "@/pages/Keywords";
import { MetaAdsPage } from "@/pages/MetaAds";
import { NotificationsPage } from "@/pages/Notifications";
import { OverviewPage } from "@/pages/Overview";
import { PlannedPage } from "@/pages/Planned";
import { RecommendationsPage } from "@/pages/Recommendations";
import { SearchTermsPage } from "@/pages/SearchTerms";
import { SettingsPage } from "@/pages/Settings";
import { ReportsPage } from "@/pages/Reports";
import { WebsiteAuditPage } from "@/pages/WebsiteAudit";

const AVAILABLE: Record<string, React.ComponentType> = {
  overview: OverviewPage,
  clients: ClientsPage,
  googleAccounts: GoogleAccountsPage,
  campaigns: CampaignsPage,
  keywords: KeywordsPage,
  searchTerms: SearchTermsPage,
  ads: AdsPage,
  conversions: ConversionsPage,
  auditCenter: AuditCenterPage,
  recommendations: RecommendationsPage,
  budget: BudgetPage,
  aiAssistant: AIAssistantPage,
  history: HistoryPage,
  websiteAudit: WebsiteAuditPage,
  clickFraud: ClickFraudPage,
  metaAds: MetaAdsPage,
  reports: ReportsPage,
  notifications: NotificationsPage,
  settings: SettingsPage,
};

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2,
        refetchOnWindowFocus: false,
        staleTime: 15_000,
      },
    },
  });
}

const router = createHashRouter([
  {
    path: "/",
    element: <AppShell />,
    children: MODULES.map((m) => {
      const Page = AVAILABLE[m.id];
      return m.path === "/"
        ? { index: true, element: Page ? <Page /> : <PlannedPage module={m} /> }
        : { path: m.path.slice(1), element: Page ? <Page /> : <PlannedPage module={m} /> };
    }),
  },
]);

const queryClient = createQueryClient();

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <BackendGate>
          <RouterProvider router={router} />
        </BackendGate>
      </TooltipProvider>
    </QueryClientProvider>
  );
}
