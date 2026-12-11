import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { moduleById } from "@/lib/modules";

import { PlannedPage } from "./Planned";

describe("planned module page", () => {
  it("states the phase and shows no figures", () => {
    const { container } = render(<PlannedPage module={{ ...moduleById("clickFraud"), status: "planned", phase: 8 }} />);
    expect(screen.getByText("Click Fraud henüz kullanılamıyor")).toBeInTheDocument();
    expect(container.textContent).toMatch(/Phase 8/);
    expect(container.textContent).not.toMatch(/\d+[.,]\d+|₺|%/);
  });
});
