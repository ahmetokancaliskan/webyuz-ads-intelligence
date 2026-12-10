import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { moduleById } from "@/lib/modules";

import { PlannedPage } from "./Planned";

describe("planned module page", () => {
  it("states the phase and shows no figures", () => {
    const { container } = render(<PlannedPage module={moduleById("websiteAudit")} />);
    expect(screen.getByText("Web Sitesi Denetimi henüz kullanılamıyor")).toBeInTheDocument();
    expect(container.textContent).toMatch(/Phase 6/);
    expect(container.textContent).not.toMatch(/\d+[.,]\d+|₺|%/);
  });
});
