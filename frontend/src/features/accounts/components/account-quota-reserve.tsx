import { useState } from "react";
import { Gauge } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  AccountQuotaReserveSchema,
  type AccountQuotaReserve as AccountQuotaReserveSettings,
  type AccountSummary,
} from "@/features/accounts/schemas";
import { useDateDisplayFormatStore } from "@/hooks/use-date-format";
import { formatDateTimeInline } from "@/utils/formatters";

type ReserveWindow = keyof AccountQuotaReserveSettings;

export type AccountQuotaReserveProps = {
  account: AccountSummary;
  busy: boolean;
  readOnly?: boolean;
  onSave: (accountId: string, reserve: AccountQuotaReserveSettings) => Promise<unknown>;
};

export function AccountQuotaReserve({ account, busy, readOnly = false, onSave }: AccountQuotaReserveProps) {
  const { t } = useTranslation();
  const dateDisplayFormat = useDateDisplayFormatStore((s) => s.dateDisplayFormat);
  const [draft, setDraft] = useState<Partial<Record<ReserveWindow, string>>>({});
  const monthlyOnly =
    account.windowMinutesMonthly != null &&
    account.windowMinutesPrimary == null &&
    account.windowMinutesSecondary == null;
  const fields: { window: ReserveWindow; label: string }[] = [
    ...(monthlyOnly ? [] : [{ window: "primaryPercent" as const, label: t("accounts.quotaReserve.primary") }]),
    {
      window: "secondaryPercent",
      label: monthlyOnly ? t("accounts.quotaReserve.monthly") : t("accounts.quotaReserve.weekly"),
    },
  ];

  const value = (window: ReserveWindow) => draft[window] ?? account.quotaReserve?.[window]?.toString() ?? "";
  const reserve = AccountQuotaReserveSchema.safeParse({
    primaryPercent: toPercent(value("primaryPercent")),
    secondaryPercent: toPercent(value("secondaryPercent")),
  });
  const changed =
    !reserve.success ||
    reserve.data.primaryPercent !== (account.quotaReserve?.primaryPercent ?? null) ||
    reserve.data.secondaryPercent !== (account.quotaReserve?.secondaryPercent ?? null);

  const save = () => {
    if (!reserve.success) return;
    // The mutation reports failures itself; the draft stays for another try.
    void onSave(account.accountId, reserve.data).then(() => setDraft({}), () => undefined);
  };

  return (
    <section className="min-w-0 rounded-lg border bg-muted/30 p-4">
      <div className="flex min-w-0 items-center gap-2.5">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10">
          <Gauge className="h-4 w-4 text-primary" aria-hidden="true" />
        </div>
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{t("accounts.quotaReserve.title")}</h3>
          <p className="text-xs text-muted-foreground">{t("accounts.quotaReserve.description")}</p>
        </div>
      </div>

      {account.quotaReserveReached ? (
        <p className="mt-3 text-xs font-medium">
          {account.quotaReservedUntil
            ? t("accounts.quotaReserve.reachedUntil", {
                time: formatDateTimeInline(account.quotaReservedUntil, dateDisplayFormat),
              })
            : t("accounts.quotaReserve.reached")}
        </p>
      ) : null}

      <form
        noValidate
        className="mt-3 space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          {fields.map(({ window, label }) => (
            <label key={window} className="space-y-1 text-xs font-medium">
              <span>{label}</span>
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                max={99}
                step={1}
                className="h-8 text-xs md:text-xs"
                placeholder={t("accounts.quotaReserve.none")}
                value={value(window)}
                disabled={busy || readOnly}
                onChange={(event) => setDraft({ ...draft, [window]: event.target.value })}
              />
            </label>
          ))}
        </div>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
          <p role={reserve.success ? undefined : "alert"} className="text-xs text-muted-foreground">
            {t(reserve.success ? "accounts.quotaReserve.optional" : "accounts.quotaReserve.invalid")}
          </p>
          <Button
            type="submit"
            size="sm"
            variant="outline"
            className="h-8 shrink-0 text-xs sm:w-28"
            disabled={busy || readOnly || !changed || !reserve.success}
          >
            {t("accounts.quotaReserve.save")}
          </Button>
        </div>
      </form>
    </section>
  );
}

function toPercent(value: string): number | null {
  return value.trim() === "" ? null : Number(value);
}
