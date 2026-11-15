import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { PluginCard } from "./PluginCard";
import type { PluginInfo } from "../types";

const plugin: PluginInfo = {
  name: "aws", version: "0.1.0", keywords: [], required_credentials: ["AWS_KEY"],
  permissions_requested: ["ec2:Describe*"], enabled: false, credentials_set: ["AWS_KEY"],
};

test("admin can toggle a plugin", async () => {
  const onToggle = vi.fn();
  render(<PluginCard plugin={plugin} isAdmin onToggle={onToggle} onSaveCredentials={async () => {}} />);
  await userEvent.click(screen.getByRole("switch", { name: "enable aws" }));
  expect(onToggle).toHaveBeenCalledWith("aws", true);
});

test("non-admin sees a disabled toggle and no credential form", () => {
  render(<PluginCard plugin={plugin} isAdmin={false} onToggle={() => {}} onSaveCredentials={async () => {}} />);
  expect(screen.getByRole("switch")).toBeDisabled();
  expect(screen.queryByLabelText("credentials")).not.toBeInTheDocument();
});

test("credential form never re-shows stored values and clears input after save", async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<PluginCard plugin={plugin} isAdmin onToggle={() => {}} onSaveCredentials={onSave} />);
  const input = screen.getByLabelText("AWS_KEY") as HTMLInputElement;
  expect(input.value).toBe("");
  expect(screen.getByText("set")).toBeInTheDocument();
  await userEvent.type(input, "super-secret");
  await userEvent.click(screen.getByRole("button", { name: /save/i }));
  expect(onSave).toHaveBeenCalledWith("aws", { AWS_KEY: "super-secret" });
  expect((screen.getByLabelText("AWS_KEY") as HTMLInputElement).value).toBe("");
  expect(document.body.textContent).not.toContain("super-secret");
});
