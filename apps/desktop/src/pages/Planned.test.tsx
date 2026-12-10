import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { moduleById } from "@/lib/modules";

import { PlannedPage } from "./Planned";

describe("planned module page", () => {
  it("states the phase and shows no figures", () => {
    const { container } = render(<PlannedPage module={moduleById("aiAssistant")} />);
    expect(screen.getByText("Yapay Zekâ Asistanı henüz kullanılamıyor")).toBeInTheDocument();
    expect(container.textContent).toMatch(/Phase 4/);
    expect(container.textContent).not.toMatch(/\d+[.,]\d+|₺|%/);
  });
});
