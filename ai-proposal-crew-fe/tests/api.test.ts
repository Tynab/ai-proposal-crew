import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, authApi, errorMessage, isOffline, onUnauthorized, proposalApi } from "@/lib/api";
import { saveAccessToken } from "@/lib/auth";
import { jsonResponse, mockFetch } from "./helpers";

afterEach(() => onUnauthorized(null));

describe("errorMessage", () => {
  it("uses a string detail as is", () => {
    expect(errorMessage({ detail: "Email này đã được đăng ký." }, 409)).toBe("Email này đã được đăng ký.");
  });

  it("formats FastAPI validation errors instead of [object Object]", () => {
    const body = { detail: [
      { loc: ["body", "email"], msg: "value is not a valid email address" },
      { loc: ["body", "password"], msg: "Value error, Mật khẩu không được vượt quá 72 bytes." },
    ] };
    expect(errorMessage(body, 422)).toBe(
      "email: value is not a valid email address; password: Mật khẩu không được vượt quá 72 bytes.",
    );
  });

  it("falls back on status", () => {
    expect(errorMessage(null, 429)).toMatch(/quá nhanh/);
    expect(errorMessage(null, 500)).toMatch(/sự cố/);
    expect(errorMessage({}, 418)).toBe("Lỗi API 418");
  });
});

describe("request", () => {
  it("sends the bearer token and parses JSON", async () => {
    saveAccessToken("token-123");
    const fetchMock = mockFetch(jsonResponse([]));
    await expect(proposalApi.list()).resolves.toEqual([]);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/backend/v1/proposals?limit=20&offset=0");
    expect(init.headers.Authorization).toBe("Bearer token-123");
    expect(init.cache).toBe("no-store");
  });

  it("does not send Authorization without a token", async () => {
    const fetchMock = mockFetch(jsonResponse({ access_token: "t", token_type: "bearer", user: {} }));
    await authApi.login({ email: "a@b.co", password: "x" });
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBeUndefined();
  });

  it("encodes ids in the path", async () => {
    const fetchMock = mockFetch(jsonResponse({}));
    await proposalApi.run("a/b");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/backend/v1/proposals/a%2Fb/run");
  });

  it("calls the unauthorized handler on 401 when signed in", async () => {
    saveAccessToken("expired");
    const handler = vi.fn();
    onUnauthorized(handler);
    mockFetch(jsonResponse({ detail: "Phiên đăng nhập không hợp lệ hoặc đã hết hạn." }, 401));
    await expect(proposalApi.list()).rejects.toMatchObject({ status: 401 });
    expect(handler).toHaveBeenCalledOnce();
  });

  it("does not call the unauthorized handler for a failed login", async () => {
    const handler = vi.fn();
    onUnauthorized(handler);
    mockFetch(jsonResponse({ detail: "Email hoặc mật khẩu không chính xác." }, 401));
    await expect(authApi.login({ email: "a@b.co", password: "x" })).rejects.toThrow("Email hoặc mật khẩu không chính xác.");
    expect(handler).not.toHaveBeenCalled();
  });

  it("turns a network failure into an offline ApiError", async () => {
    mockFetch(new TypeError("Failed to fetch"));
    const error = await proposalApi.list().catch(reason => reason);
    expect(error).toBeInstanceOf(ApiError);
    expect(isOffline(error)).toBe(true);
  });

  it("treats proxy errors as offline but not validation errors", () => {
    expect(isOffline(new ApiError("bad gateway", 502))).toBe(true);
    expect(isOffline(new ApiError("invalid", 422))).toBe(false);
  });
});
