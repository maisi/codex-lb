import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AccountQuotaReserve } from "@/features/accounts/components/account-quota-reserve";
import { createAccountSummary } from "@/test/mocks/factories";
import { formatDateTimeInline } from "@/utils/formatters";

const fiveHour = () => screen.getByLabelText("5-hour reserve (%)");
const weekly = () => screen.getByLabelText("Weekly reserve (%)");
const saveButton = () => screen.getByRole("button", { name: "Save reserve" });
const STORED = { primaryPercent: 20, secondaryPercent: 15 };

describe("AccountQuotaReserve", () => {
  it("starts without a reserve and saves both windows together", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(<AccountQuotaReserve account={createAccountSummary()} busy={false} onSave={onSave} />);
    expect(fiveHour()).toHaveValue(null);
    expect(weekly()).toHaveValue(null);
    expect(saveButton()).toBeDisabled();

    await user.type(fiveHour(), "20");
    await user.type(weekly(), "20");
    await user.click(saveButton());

    expect(onSave).toHaveBeenCalledWith("acc_primary", { primaryPercent: 20, secondaryPercent: 20 });
  });

  it("removes one reserve and keeps the other when a field is cleared", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(
      <AccountQuotaReserve account={createAccountSummary({ quotaReserve: STORED })} busy={false} onSave={onSave} />,
    );
    expect(fiveHour()).toHaveValue(20);
    await user.clear(fiveHour());
    await user.click(saveButton());

    expect(onSave).toHaveBeenCalledWith("acc_primary", { primaryPercent: null, secondaryPercent: 15 });
  });

  it.each(["0", "100", "-3", "12.5"])("does not save %s percent", (value) => {
    render(<AccountQuotaReserve account={createAccountSummary()} busy={false} onSave={vi.fn()} />);
    fireEvent.change(weekly(), { target: { value } });

    expect(screen.getByRole("alert")).toHaveTextContent("Enter whole percentages from 1 to 99.");
    expect(saveButton()).toBeDisabled();
  });

  it("keeps the edited value when saving fails", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockRejectedValue(new Error("offline"));

    render(
      <AccountQuotaReserve account={createAccountSummary({ quotaReserve: STORED })} busy={false} onSave={onSave} />,
    );
    fireEvent.change(weekly(), { target: { value: "30" } });
    await user.click(saveButton());

    await waitFor(() => expect(onSave).toHaveBeenCalled());
    expect(weekly()).toHaveValue(30);
    expect(saveButton()).toBeEnabled();
  });

  it("says when the proxy uses the account again", () => {
    const quotaReservedUntil = "2026-01-01T19:00:00Z";
    const held = createAccountSummary({ quotaReserve: STORED, quotaReserveReached: true, quotaReservedUntil });
    const { rerender } = render(<AccountQuotaReserve account={held} busy={false} onSave={vi.fn()} />);
    expect(
      screen.getByText(
        `Reserve reached. The proxy uses this account again from ${formatDateTimeInline(quotaReservedUntil)}.`,
      ),
    ).toBeInTheDocument();

    rerender(<AccountQuotaReserve account={{ ...held, quotaReservedUntil: null }} busy={false} onSave={vi.fn()} />);
    expect(
      screen.getByText("Reserve reached. The proxy uses this account again after the quota resets."),
    ).toBeInTheDocument();
  });

  it("offers a single monthly reserve on plans with only a monthly quota", () => {
    render(
      <AccountQuotaReserve
        account={createAccountSummary({
          windowMinutesPrimary: null,
          windowMinutesSecondary: null,
          windowMinutesMonthly: 43_200,
        })}
        busy={false}
        onSave={vi.fn()}
      />,
    );

    expect(screen.getByLabelText("Monthly reserve (%)")).toBeInTheDocument();
    expect(screen.queryByLabelText("5-hour reserve (%)")).not.toBeInTheDocument();
  });

  it("is read-only without write access", () => {
    render(
      <AccountQuotaReserve account={createAccountSummary({ quotaReserve: STORED })} busy={false} readOnly onSave={vi.fn()} />,
    );

    expect(fiveHour()).toBeDisabled();
    expect(weekly()).toBeDisabled();
    expect(saveButton()).toBeDisabled();
  });
});
