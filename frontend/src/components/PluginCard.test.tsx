import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { PluginCard } from "./PluginCard";
import type { PluginInfo } from "../types";

const base: PluginInfo = {
  name: "aws", version: "0.1.0", description: "EC2 things", keywords: [], required_credentials: ["AWS_KEY"],
  optional_credentials: [], permissions_requested: ["read:ec2", "write:ec2.start"], granted_permissions: [],
  permissions_reviewed: false, enabled: false, status: "available", installed: false, credentials_set: [],
  validated_at: null, validation_detail: null,
  tools: [{ name: "start_instance", description: "Start", permission: "write:ec2.start", mutating: true }],
};
const noop = () => {};
const renderCard = (over: Partial<PluginInfo>, extra: Record<string, unknown> = {}) =>
  render(
    <PluginCard
      plugin={{ ...base, ...over }}
      isAdmin
      onAction={noop}
      onSaveCredentials={async () => {}}
      onSavePermissions={noop}
      {...extra}
    />,
  );

test("shows the lifecycle status and the tools the plugin contributes", () => {
  renderCard({});
  expect(screen.getByText("available")).toBeInTheDocument();
  expect(screen.getByText(/1 tools/)).toBeInTheDocument();
});

test("an available plugin can only be installed first", async () => {
  const onAction = vi.fn();
  renderCard({}, { onAction });
  expect(screen.queryByLabelText("credentials")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Install" }));
  expect(onAction).toHaveBeenCalledWith("aws", "install");
});

test("non-admin sees status but no controls", () => {
  renderCard({ installed: true, status: "ready" }, { isAdmin: false });
  expect(screen.getByText("ready")).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

test("Activate is disabled until the plugin is ready", async () => {
  const onAction = vi.fn();
  const { rerender } = renderCard({ installed: true, status: "needs_validation" }, { onAction });
  expect(screen.getByRole("button", { name: "Activate" })).toBeDisabled();
  rerender(
    <PluginCard plugin={{ ...base, installed: true, status: "ready" }} isAdmin onAction={onAction}
      onSaveCredentials={async () => {}} onSavePermissions={noop} />,
  );
  await userEvent.click(screen.getByRole("button", { name: "Activate" }));
  expect(onAction).toHaveBeenCalledWith("aws", "enable");
});

test("permissions are chosen explicitly and saved as a list", async () => {
  const onSavePermissions = vi.fn();
  renderCard({ installed: true, status: "needs_permissions" }, { onSavePermissions });
  await userEvent.click(screen.getByLabelText("read:ec2"));
  await userEvent.click(screen.getByRole("button", { name: "Save permissions" }));
  expect(onSavePermissions).toHaveBeenCalledWith("aws", ["read:ec2"]);
});

test("a failed validation shows only the error type", () => {
  renderCard({ installed: true, status: "needs_validation", validation_detail: "ConnectTimeout" });
  expect(screen.getByRole("status")).toHaveTextContent("ConnectTimeout");
});

test("credential form never re-shows stored values and clears input after save", async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  renderCard({ installed: true, status: "needs_credentials", credentials_set: ["AWS_KEY"] }, { onSaveCredentials: onSave });
  const input = screen.getByLabelText("AWS_KEY") as HTMLInputElement;
  expect(input.value).toBe("");
  await userEvent.type(input, "super-secret");
  await userEvent.click(screen.getByRole("button", { name: /save credentials/i }));
  expect(onSave).toHaveBeenCalledWith("aws", { AWS_KEY: "super-secret" });
  expect((screen.getByLabelText("AWS_KEY") as HTMLInputElement).value).toBe("");
  expect(document.body.textContent).not.toContain("super-secret");
});

test("a passing validation note is not shown as a failure", () => {
  renderCard({ installed: true, status: "ready", validation_detail: "no token: only local logs can be read" });
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  expect(screen.getByText(/Validated: no token/)).toBeInTheDocument();
});
