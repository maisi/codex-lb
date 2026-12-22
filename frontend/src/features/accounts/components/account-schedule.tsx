import { useState } from "react";
import { CalendarClock, TriangleAlert } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  ACCOUNT_SCHEDULE_DAYS,
  type AccountSchedule as AccountScheduleSettings,
  type AccountScheduleDay,
  type AccountSummary,
} from "@/features/accounts/schemas";
import { formatScheduleTimeForInput } from "@/features/automations/time-utils";
import { useDateDisplayFormatStore } from "@/hooks/use-date-format";
import { useTimeFormatStore } from "@/hooks/use-time-format";
import { cn } from "@/lib/utils";
import { formatDateTimeInline } from "@/utils/formatters";

const MINUTES_PER_DAY = 24 * 60;
const FIVE_HOURS = 5 * 60;

export type AccountScheduleProps = {
  account: AccountSummary;
  busy: boolean;
  readOnly?: boolean;
  onSave: (accountId: string, schedule: AccountScheduleSettings | null) => Promise<unknown>;
};

export function AccountSchedule({ account, busy, readOnly = false, onSave }: AccountScheduleProps) {
  const { t } = useTranslation();
  const dateDisplayFormat = useDateDisplayFormatStore((s) => s.dateDisplayFormat);
  const [draft, setDraft] = useState<AccountScheduleSettings | null>(null);
  const stored = account.schedule ?? null;
  const reserved = account.reserved === true;
  // The server reports an unreadable stored schedule as "reserved, no schedule".
  const unreadable = reserved && stored === null;
  const schedule = draft ?? stored ?? (unreadable ? newSchedule() : null);
  const disabled = busy || readOnly;

  const save = (next: AccountScheduleSettings | null) => {
    // The mutation reports failures itself; the draft stays for another try.
    void onSave(account.accountId, next).then(() => setDraft(null), () => undefined);
  };

  const toggle = (checked: boolean) => {
    if (checked) {
      setDraft(newSchedule());
    } else if (stored !== null || unreadable) {
      save(null);
    } else {
      setDraft(null);
    }
  };

  return (
    <section className="min-w-0 rounded-lg border bg-muted/30 p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10">
            <CalendarClock className="h-4 w-4 text-primary" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold">{t("accounts.schedule.title")}</h3>
            <p className="text-xs text-muted-foreground">{t("accounts.schedule.description")}</p>
          </div>
        </div>
        <Switch
          aria-label={t("accounts.schedule.enableAria")}
          className="shrink-0"
          checked={schedule !== null}
          disabled={disabled}
          onCheckedChange={toggle}
        />
      </div>

      {reserved ? (
        <p className="mt-3 text-xs font-medium">
          {unreadable
            ? t("accounts.schedule.unreadable")
            : account.reservedUntil
              ? t("accounts.schedule.reservedUntil", {
                  time: formatDateTimeInline(account.reservedUntil, dateDisplayFormat),
                })
              : t("accounts.schedule.reservedIndefinitely")}
        </p>
      ) : null}

      {schedule !== null ? (
        <ScheduleFields
          schedule={schedule}
          disabled={disabled}
          canSave={draft !== null || unreadable}
          onChange={(change) => setDraft({ ...schedule, ...change })}
          onSave={() => save(schedule)}
        />
      ) : null}
    </section>
  );
}

type ScheduleFieldsProps = {
  schedule: AccountScheduleSettings;
  disabled: boolean;
  canSave: boolean;
  onChange: (change: Partial<AccountScheduleSettings>) => void;
  onSave: () => void;
};

function ScheduleFields({ schedule, disabled, canSave, onChange, onSave }: ScheduleFieldsProps) {
  const { t } = useTranslation();
  const complete = schedule.days.length > 0 && schedule.reservedFrom !== "" && schedule.reservedUntil !== "";

  const toggleDay = (day: AccountScheduleDay) => {
    onChange({
      days: ACCOUNT_SCHEDULE_DAYS.filter((item) => (item === day) !== schedule.days.includes(item)),
    });
  };

  return (
    <div className="mt-3 space-y-3">
      <div className="grid gap-3 sm:grid-cols-[auto_auto_minmax(0,1fr)]">
        <label className="space-y-1 text-xs font-medium">
          <span>{t("accounts.schedule.from")}</span>
          <Input
            type="time"
            className="h-8 text-xs md:text-xs"
            value={schedule.reservedFrom}
            disabled={disabled}
            onChange={(event) => onChange({ reservedFrom: event.target.value })}
          />
        </label>
        <label className="space-y-1 text-xs font-medium">
          <span>{t("accounts.schedule.until")}</span>
          <Input
            type="time"
            className="h-8 text-xs md:text-xs"
            value={schedule.reservedUntil}
            disabled={disabled}
            onChange={(event) => onChange({ reservedUntil: event.target.value })}
          />
        </label>
        <div className="min-w-0 space-y-1 text-xs font-medium">
          <span>{t("accounts.schedule.timezone")}</span>
          <Select value={schedule.timezone} onValueChange={(timezone) => onChange({ timezone })} disabled={disabled}>
            <SelectTrigger size="sm" className="w-full min-w-0 text-xs" aria-label={t("accounts.schedule.timezone")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {timezoneOptions(schedule.timezone).map((timezone) => (
                <SelectItem key={timezone} value={timezone}>{timezone}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div role="group" aria-label={t("accounts.schedule.days")} className="grid grid-cols-4 gap-1.5 sm:grid-cols-7">
        {ACCOUNT_SCHEDULE_DAYS.map((day) => {
          const selected = schedule.days.includes(day);
          return (
            <Button
              key={day}
              type="button"
              size="sm"
              variant="outline"
              aria-pressed={selected}
              disabled={disabled}
              className={cn(
                "h-8 text-xs font-medium",
                selected
                  ? "border-primary/35 bg-primary/15 text-primary hover:bg-primary/20 hover:text-primary"
                  : "text-muted-foreground",
              )}
              onClick={() => toggleDay(day)}
            >
              {t(`settings.routing.workingDays.days.${day}`)}
            </Button>
          );
        })}
      </div>

      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-xs font-medium">{t("accounts.schedule.buffer")}</p>
          <p className="text-xs text-muted-foreground">{t("accounts.schedule.bufferDescription")}</p>
        </div>
        <Switch
          aria-label={t("accounts.schedule.buffer")}
          className="shrink-0"
          checked={schedule.fiveHourBuffer}
          disabled={disabled}
          onCheckedChange={(fiveHourBuffer) => onChange({ fiveHourBuffer })}
        />
      </div>

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
        {complete ? <PoolHours schedule={schedule} /> : (
          <p className="text-xs text-muted-foreground">{t("accounts.schedule.incomplete")}</p>
        )}
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="h-8 shrink-0 text-xs sm:w-28"
          disabled={disabled || !canSave || !complete}
          onClick={onSave}
        >
          {t("accounts.schedule.save")}
        </Button>
      </div>
    </div>
  );
}

function PoolHours({ schedule }: { schedule: AccountScheduleSettings }) {
  const { t } = useTranslation();
  const timeFormat = useTimeFormatStore((s) => s.timeFormat);
  const from = toMinutes(schedule.reservedFrom);
  const until = toMinutes(schedule.reservedUntil);
  const buffer = schedule.fiveHourBuffer ? FIVE_HOURS : 0;
  // Equal times mean a full day, as on the server.
  const reservedMinutes = modDay(until - from) || MINUTES_PER_DAY;
  const everyDay = schedule.days.length === ACCOUNT_SCHEDULE_DAYS.length;
  const consecutiveDays = ACCOUNT_SCHEDULE_DAYS.some(
    (day, index) =>
      schedule.days.includes(day) &&
      schedule.days.includes(ACCOUNT_SCHEDULE_DAYS[(index + 1) % ACCOUNT_SCHEDULE_DAYS.length]),
  );

  if (consecutiveDays && reservedMinutes + buffer >= MINUTES_PER_DAY) {
    return (
      <p role="alert" className="flex items-start gap-1.5 text-xs text-amber-700 dark:text-amber-300">
        <TriangleAlert className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
        {t(
          reservedMinutes < MINUTES_PER_DAY ? "accounts.schedule.bufferLeavesNoTime" : "accounts.schedule.noTime",
        )}
      </p>
    );
  }
  return (
    <p className="text-xs text-muted-foreground">
      {t(everyDay ? "accounts.schedule.poolHours" : "accounts.schedule.poolHoursSelectedDays", {
        from: formatScheduleTimeForInput(schedule.reservedUntil, timeFormat),
        until: formatScheduleTimeForInput(fromMinutes(from - buffer), timeFormat),
      })}
    </p>
  );
}

function newSchedule(): AccountScheduleSettings {
  return {
    timezone: localTimezone(),
    days: [...ACCOUNT_SCHEDULE_DAYS],
    reservedFrom: "08:00",
    reservedUntil: "20:00",
    fiveHourBuffer: true,
  };
}

function localTimezone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

function timezoneOptions(current: string): string[] {
  const known = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
  return Array.from(new Set([current, localTimezone(), "UTC", ...known]));
}

function modDay(minutes: number): number {
  return ((minutes % MINUTES_PER_DAY) + MINUTES_PER_DAY) % MINUTES_PER_DAY;
}

function toMinutes(time: string): number {
  const [hours, minutes] = time.split(":").map(Number);
  return hours * 60 + minutes;
}

function fromMinutes(minutes: number): string {
  const value = modDay(minutes);
  return [Math.floor(value / 60), value % 60].map((part) => String(part).padStart(2, "0")).join(":");
}
