import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { ApprovalCard } from "./ApprovalCard";
import type { ApprovalPayload } from "../types";

const base: ApprovalPayload = {
  type: "approval_required",
  action_id: "a1",
  kind: "execute",
  plugin: "github",
  description: "Patch stats.py",
  diff_or_command: "-old\n+new",
  reason: "average is wrong",
  risk_level: "low",
  revertible: true,
  resources: ["repo:stats.py"],
};

test("shows description, reason, risk, resources, diff and revertible flag", () => {
  render(<ApprovalCard payload={base} onDecide={() => {}} />);
  expect(screen.getByText("Patch stats.py")).toBeInTheDocument();
  expect(screen.getByText(/average is wrong/)).toBeInTheDocument();
  expect(screen.getByText(/risk: low/)).toBeInTheDocument();
  expect(screen.getByText(/repo:stats.py/)).toBeInTheDocument();
  expect(screen.getByLabelText("proposed change")).toHaveTextContent("+new");
  expect(screen.getByText(/Can be undone/)).toBeInTheDocument();
});

test("flags not_revertible actions", () => {
  render(<ApprovalCard payload={{ ...base, revertible: false }} onDecide={() => {}} />);
  expect(screen.getByText(/not_revertible/)).toBeInTheDocument();
});

test("has exactly Approve and Reject buttons and reports the decision", async () => {
  const onDecide = vi.fn();
  render(<ApprovalCard payload={base} onDecide={onDecide} />);
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Approve", "Reject"]);
  await userEvent.click(screen.getByRole("button", { name: "Approve" }));
  await userEvent.click(screen.getByRole("button", { name: "Reject" }));
  expect(onDecide.mock.calls).toEqual([["approve"], ["reject"]]);
});

test("buttons are disabled while a decision is in flight", () => {
  render(<ApprovalCard payload={base} busy onDecide={() => {}} />);
  expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
});
