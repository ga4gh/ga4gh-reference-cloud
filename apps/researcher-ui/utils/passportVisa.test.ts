import { describe, expect, it } from "vitest";

import { ACCESS_STATUS_CLASSES, assertionStatus, type PassportVisa, PassportVisaAssertionStatus } from "./passportVisa";

const visa = (assertion: PassportVisa["assertion"]): PassportVisa => ({
  id: "ga4gh_visa:example",
  name: "Example visa",
  description: "",
  assertion,
});

describe("assertionStatus", () => {
  it("is NotRequested without a visa or a request", () => {
    expect(assertionStatus(null)).toBe(PassportVisaAssertionStatus.NotRequested);
    expect(assertionStatus(visa(null))).toBe(PassportVisaAssertionStatus.NotRequested);
  });

  it("is the request's current status", () => {
    const requested = visa({
      userId: "u1",
      currentStatus: PassportVisaAssertionStatus.Approved,
      currentStatusAt: "2026-12-01T00:00:00Z",
    });
    expect(assertionStatus(requested)).toBe(PassportVisaAssertionStatus.Approved);
  });
});

describe("ACCESS_STATUS_CLASSES", () => {
  it("styles every status", () => {
    for (const status of Object.values(PassportVisaAssertionStatus)) {
      expect(ACCESS_STATUS_CLASSES[status]).toMatch(/^ga4gh-status ga4gh-status--/);
    }
  });
});
