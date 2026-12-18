import { describe, expect, it } from "vitest";
import { isActive, markdownFileName } from "@/lib/format";

describe("markdownFileName", () => {
  it("keeps Vietnamese titles readable", () => {
    expect(markdownFileName("Đề xuất triển khai CRM cho Ánh Dương")).toBe("de-xuat-trien-khai-crm-cho-anh-duong.md");
  });

  it("falls back when nothing is left", () => {
    expect(markdownFileName("!!! ???")).toBe("proposal.md");
  });

  it("limits the length", () => {
    expect(markdownFileName("a ".repeat(200)).length).toBeLessThanOrEqual(83);
  });
});

describe("isActive", () => {
  it("is true only while the crew is queued or running", () => {
    expect(isActive("queued")).toBe(true);
    expect(isActive("running")).toBe(true);
    expect(isActive("draft")).toBe(false);
    expect(isActive("failed")).toBe(false);
  });
});
