import { describe, expect, it } from "vitest";

import { searchKey } from "./text";

describe("searchKey", () => {
  it("folds Turkish casing and letters like the backend", () => {
    expect(searchKey("  DİŞ   İMPLANT ")).toBe("dis implant");
    expect(searchKey("IŞIK")).toBe("isik");
    expect(searchKey("Çağrı Öğün")).toBe("cagri ogun");
    expect(searchKey("café")).toBe("cafe");
  });
});
