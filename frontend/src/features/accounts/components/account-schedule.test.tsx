import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccountSchedule } from "@/features/accounts/components/account-schedule";
import type { AccountSchedule as AccountScheduleSettings } from "@/features/accounts/schemas";
import { useTimeFormatStore } from "@/hooks/use-time-format";
import { createAccountSummary } from "@/test/mocks/factories";
import { formatDateTimeInline } from "@/utils/formatters";

const DAYTIME: AccountScheduleSettings = {
  timezone: "Europe/Vienna",
  days: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
  reservedFrom: "08:00",
  reservedUntil: "20:00",
  fiveHourBuffer: true,
};

const enableSwitch = () => screen.getByRole("switch", { name: "Enable reserved hours" });
const saveButton = () => screen.getByRole("button", { name: "Save hours" });

describe("AccountSchedule", () => {
  beforeEach(() => {
    useTimeFormatStore.setState({ timeFormat: "24h" });
  });

  it("follows the dashboard time format", () => {
    useTimeFormatStore.setState({ timeFormat: "12h" });
    render(<AccountSchedule account={createAccountSummary({ schedule: DAYTIME })} busy={false} onSave={vi.fn()} />);

    expect(screen.getByText("The proxy uses this account from 08:00 PM to 03:00 AM.")).toBeInTheDocument();
  });

  it("offers daytime hours in the browser timezone and saves them only on request", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(<AccountSchedule account={createAccountSummary()} busy={false} onSave={onSave} />);
    expect(enableSwitch()).not.toBeChecked();

    await user.click(enableSwitch());
    expect(screen.getByText("The proxy uses this account from 20:00 to 03:00.")).toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();

    await user.click(saveButton());
    expect(onSave).toHaveBeenCalledWith("acc_primary", {
      ...DAYTIME,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    });
  });

  it("saves edited hours, days and buffer", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(<AccountSchedule account={createAccountSummary({ schedule: DAYTIME })} busy={false} onSave={onSave} />);
    expect(saveButton()).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Reserved from"), { target: { value: "09:30" } });
    await user.click(screen.getByRole("button", { name: "Sat" }));
    await user.click(screen.getByRole("switch", { name: "Keep a full 5-hour quota" }));
    expect(
      screen.getByText("Between reserved days the proxy uses this account from 20:00 to 09:30. Other days stay free."),
    ).toBeInTheDocument();

    await user.click(saveButton());
    expect(onSave).toHaveBeenCalledWith("acc_primary", {
      ...DAYTIME,
      days: ["mon", "tue", "wed", "thu", "fri", "sun"],
      reservedFrom: "09:30",
      fiveHourBuffer: false,
    });
  });

  it("removes a stored schedule when switched off", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(<AccountSchedule account={createAccountSummary({ schedule: DAYTIME })} busy={false} onSave={onSave} />);
    await user.click(enableSwitch());

    expect(onSave).toHaveBeenCalledWith("acc_primary", null);
  });

  it("keeps the edited hours when saving fails", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockRejectedValue(new Error("offline"));

    render(<AccountSchedule account={createAccountSummary({ schedule: DAYTIME })} busy={false} onSave={onSave} />);
    fireEvent.change(screen.getByLabelText("Reserved until"), { target: { value: "18:00" } });
    await user.click(saveButton());

    await waitFor(() => expect(onSave).toHaveBeenCalled());
    expect(screen.getByLabelText("Reserved until")).toHaveValue("18:00");
    expect(saveButton()).toBeEnabled();
  });

  it("does not save hours without a day", async () => {
    const user = userEvent.setup();

    render(
      <AccountSchedule
        account={createAccountSummary({ schedule: { ...DAYTIME, days: ["mon"] } })}
        busy={false}
        onSave={vi.fn()}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Mon" }));

    expect(screen.getByText("Set both times and pick at least one day.")).toBeInTheDocument();
    expect(saveButton()).toBeDisabled();
  });

  it.each([
    ["the buffer uses up the night", { reservedFrom: "05:00", reservedUntil: "00:00" }, /5-hour buffer leaves the proxy no time/],
    ["the hours cover the whole day", { reservedFrom: "08:00", reservedUntil: "08:00" }, /^These hours leave the proxy no time/],
  ])("warns when %s", (_case, hours, message) => {
    render(
      <AccountSchedule
        account={createAccountSummary({ schedule: { ...DAYTIME, ...hours } })}
        busy={false}
        onSave={vi.fn()}
      />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent(message);
  });

  it("says when the proxy may use the account again", () => {
    const reservedUntil = "2026-01-01T19:00:00Z";
    render(
      <AccountSchedule
        account={createAccountSummary({ schedule: DAYTIME, reserved: true, reservedUntil })}
        busy={false}
        onSave={vi.fn()}
      />,
    );

    expect(
      screen.getByText(`Reserved now. The proxy uses it again from ${formatDateTimeInline(reservedUntil)}.`),
    ).toBeInTheDocument();
  });

  it("explains an unreadable stored schedule and can clear it", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(
      <AccountSchedule
        account={createAccountSummary({ schedule: null, reserved: true, reservedUntil: null })}
        busy={false}
        onSave={onSave}
      />,
    );
    expect(screen.getByText(/stored schedule cannot be read/)).toBeInTheDocument();
    expect(saveButton()).toBeEnabled();

    await user.click(enableSwitch());
    expect(onSave).toHaveBeenCalledWith("acc_primary", null);
  });

  it("is read-only without write access", () => {
    render(<AccountSchedule account={createAccountSummary({ schedule: DAYTIME })} busy={false} readOnly onSave={vi.fn()} />);

    expect(enableSwitch()).toBeDisabled();
    expect(screen.getByLabelText("Reserved from")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Mon" })).toBeDisabled();
    expect(saveButton()).toBeDisabled();
  });
});
