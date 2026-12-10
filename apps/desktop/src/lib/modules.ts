import {
  Activity,
  BadgeAlert,
  Bell,
  Bot,
  Building2,
  ClipboardCheck,
  FileBarChart2,
  Globe,
  History,
  KeyRound,
  LayoutDashboard,
  Lightbulb,
  Megaphone,
  Search,
  Settings,
  ShieldAlert,
  Target,
  Wallet,
  type LucideIcon,
} from "lucide-react";

/**
 * Single source of truth for navigation and module availability.
 * A module is either `available` (works end-to-end today) or `planned` with
 * the phase that delivers it. Planned modules never render fake data.
 */
export interface AppModule {
  id: string;
  path: string;
  icon: LucideIcon;
  status: "available" | "planned";
  phase?: number;
  shortcut?: string;
}

export const MODULES: AppModule[] = [
  { id: "overview", path: "/", icon: LayoutDashboard, status: "available", shortcut: "G O" },
  { id: "clients", path: "/clients", icon: Building2, status: "available", shortcut: "G C" },
  { id: "googleAccounts", path: "/google-accounts", icon: KeyRound, status: "available", shortcut: "G G" },
  { id: "campaigns", path: "/campaigns", icon: Megaphone, status: "available", shortcut: "G K" },
  { id: "keywords", path: "/keywords", icon: Target, status: "planned", phase: 2 },
  { id: "searchTerms", path: "/search-terms", icon: Search, status: "planned", phase: 2 },
  { id: "ads", path: "/ads", icon: FileBarChart2, status: "planned", phase: 2 },
  { id: "conversions", path: "/conversions", icon: Activity, status: "planned", phase: 2 },
  { id: "auditCenter", path: "/audit", icon: ClipboardCheck, status: "planned", phase: 3 },
  { id: "recommendations", path: "/recommendations", icon: Lightbulb, status: "planned", phase: 3 },
  { id: "budget", path: "/budget", icon: Wallet, status: "planned", phase: 3 },
  { id: "aiAssistant", path: "/ai", icon: Bot, status: "planned", phase: 4 },
  { id: "websiteAudit", path: "/website-audit", icon: Globe, status: "planned", phase: 6 },
  { id: "clickFraud", path: "/click-fraud", icon: ShieldAlert, status: "planned", phase: 8 },
  { id: "reports", path: "/reports", icon: BadgeAlert, status: "planned", phase: 6 },
  { id: "history", path: "/history", icon: History, status: "planned", phase: 5 },
  { id: "notifications", path: "/notifications", icon: Bell, status: "planned", phase: 2 },
  { id: "settings", path: "/settings", icon: Settings, status: "available", shortcut: "G S" },
];

export const NAV_GROUPS: { id: string; modules: string[] }[] = [
  { id: "workspace", modules: ["overview", "clients", "googleAccounts"] },
  { id: "data", modules: ["campaigns", "keywords", "searchTerms", "ads", "conversions"] },
  { id: "intelligence", modules: ["auditCenter", "recommendations", "budget", "aiAssistant"] },
  { id: "extended", modules: ["websiteAudit", "clickFraud", "reports"] },
  { id: "system", modules: ["history", "notifications", "settings"] },
];

export function moduleById(id: string): AppModule {
  const m = MODULES.find((x) => x.id === id);
  if (!m) throw new Error(`unknown module ${id}`);
  return m;
}
