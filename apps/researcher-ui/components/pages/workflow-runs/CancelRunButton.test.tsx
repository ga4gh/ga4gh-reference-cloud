// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import CancelRunButton from "./CancelRunButton";

const RUN_PATH = "/api/ga4gh/wes/p1/v1/runs/r1";

beforeAll(() => {
  // jsdom has <dialog> but not its modal methods: these open and close it the same way, by its open attribute
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open");
  };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderButton() {
  const onCancelled = vi.fn();
  const view = render(<CancelRunButton runPath={RUN_PATH} onCancelled={onCancelled} />);
  const dialog = view.container.querySelector("dialog") as HTMLDialogElement;
  return { onCancelled, dialog, inDialog: within(dialog) };
}

describe("CancelRunButton", () => {
  it("asks first, and sends nothing until confirmed", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const { dialog, inDialog } = renderButton();

    expect(dialog.hasAttribute("open")).toBe(false);
    await userEvent.click(screen.getAllByRole("button", { name: "Cancel run" })[0]);
    expect(dialog.hasAttribute("open")).toBe(true);
    expect(inDialog.getByText("Cancel this run?")).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("closes on Keep running, sending nothing", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const { onCancelled, dialog, inDialog } = renderButton();

    await userEvent.click(screen.getAllByRole("button", { name: "Cancel run" })[0]);
    await userEvent.click(inDialog.getByRole("button", { name: "Keep running", hidden: true }));

    expect(dialog.hasAttribute("open")).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onCancelled).not.toHaveBeenCalled();
  });

  it("cancels once confirmed, with one POST", async () => {
    const fetchMock = vi.fn(async () => Response.json({ run_id: "r1" }));
    vi.stubGlobal("fetch", fetchMock);
    const { onCancelled, dialog, inDialog } = renderButton();

    await userEvent.click(screen.getAllByRole("button", { name: "Cancel run" })[0]);
    await userEvent.click(inDialog.getByRole("button", { name: "Cancel run", hidden: true }));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith(`${RUN_PATH}/cancel`, { method: "POST" });
    expect(onCancelled).toHaveBeenCalledTimes(1);
    expect(dialog.hasAttribute("open")).toBe(false);
  });

  it("disables both buttons while the cancellation is sent", async () => {
    let answer: (response: Response) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>((resolve) => (answer = resolve))),
    );
    const { inDialog } = renderButton();

    await userEvent.click(screen.getAllByRole("button", { name: "Cancel run" })[0]);
    await userEvent.click(inDialog.getByRole("button", { name: "Cancel run", hidden: true }));

    const sending = inDialog.getByRole("button", { name: "Cancelling…", hidden: true }) as HTMLButtonElement;
    const keep = inDialog.getByRole("button", { name: "Keep running", hidden: true }) as HTMLButtonElement;
    expect(sending.disabled && keep.disabled).toBe(true);
    answer(Response.json({ run_id: "r1" }));
  });

  it("shows the platform's refusal, and stays open", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ msg: "the run already ended" }, { status: 409 })),
    );
    const { onCancelled, dialog, inDialog } = renderButton();

    await userEvent.click(screen.getAllByRole("button", { name: "Cancel run" })[0]);
    await userEvent.click(inDialog.getByRole("button", { name: "Cancel run", hidden: true }));

    expect(inDialog.getByRole("alert", { hidden: true }).textContent).toBe(
      "Could not cancel the run: the run already ended.",
    );
    expect(dialog.hasAttribute("open")).toBe(true);
    expect(onCancelled).not.toHaveBeenCalled();
    // it can be tried again
    expect((inDialog.getByRole("button", { name: "Cancel run", hidden: true }) as HTMLButtonElement).disabled).toBe(
      false,
    );
  });

  it("says when the platform answers without a message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("bad gateway", { status: 502 })),
    );
    const { inDialog } = renderButton();

    await userEvent.click(screen.getAllByRole("button", { name: "Cancel run" })[0]);
    await userEvent.click(inDialog.getByRole("button", { name: "Cancel run", hidden: true }));

    expect(inDialog.getByRole("alert", { hidden: true }).textContent).toBe(
      "Could not cancel the run: the platform answered 502.",
    );
  });

  it("clears an earlier error when reopened", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ msg: "nope" }, { status: 409 })),
    );
    const { inDialog } = renderButton();

    await userEvent.click(screen.getAllByRole("button", { name: "Cancel run" })[0]);
    await userEvent.click(inDialog.getByRole("button", { name: "Cancel run", hidden: true }));
    await userEvent.click(inDialog.getByRole("button", { name: "Keep running", hidden: true }));
    await userEvent.click(screen.getAllByRole("button", { name: "Cancel run" })[0]);

    expect(inDialog.queryByRole("alert", { hidden: true })).toBeNull();
  });
});
