import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import {
  consumeRateLimitResetCredit,
  consumeAccountUsageResetCredit,
  deleteAccount,
  exportAccountAuth,
  getAccountTrends,
  getAccountUsageResetCredits,
  getRateLimitResetCredits,
  importAccount,
  listAccounts,
  pauseAccount,
  probeAccount,
  reactivateAccount,
  setAccountAlias,
  updateAccount,
  updateAccountLimitWarmup,
  updateAccountQuotaReserve,
  updateAccountRoutingPolicy,
  updateAccountSchedule,
  warmupAccount,
} from "@/features/accounts/api";
import type {
  AccountQuotaReserve,
  AccountRoutingPolicy,
  AccountSchedule,
  AccountUsageResetConsumeResponse,
} from "@/features/accounts/schemas";

async function invalidateAccountRelatedQueries(queryClient: ReturnType<typeof useQueryClient>, accountId?: string) {
  const invalidations = [
    queryClient.invalidateQueries({ queryKey: ["accounts", "list"] }),
    queryClient.invalidateQueries({ queryKey: ["dashboard", "overview"] }),
    queryClient.invalidateQueries({ queryKey: ["dashboard", "projections"] }),
  ];
  if (accountId) {
    invalidations.push(queryClient.invalidateQueries({ queryKey: ["accounts", "trends", accountId] }));
    invalidations.push(queryClient.invalidateQueries({ queryKey: ["accounts", "usage-reset-credits", accountId] }));
  } else {
    invalidations.push(queryClient.invalidateQueries({ queryKey: ["accounts", "trends"] }));
    invalidations.push(queryClient.invalidateQueries({ queryKey: ["accounts", "usage-reset-credits"] }));
  }
  await Promise.all(invalidations);
}

function usageResetToastMessage(data: AccountUsageResetConsumeResponse, t: ReturnType<typeof useTranslation>["t"]): string {
  const changed =
    data.primaryUsedPercentBefore !== data.primaryUsedPercentAfter ||
    data.secondaryUsedPercentBefore !== data.secondaryUsedPercentAfter ||
    data.accountStatusBefore !== data.accountStatusAfter;
  if (data.code === "reset") {
    return changed ? t("accounts.toasts.usageResetApplied") : t("accounts.toasts.usageResetAppliedUnchanged");
  }
  if (data.code === "already_redeemed") {
    return t("accounts.toasts.usageResetAlreadyApplied");
  }
  if (data.code === "no_credit") {
    return t("accounts.toasts.noUsageResetCredits");
  }
  if (data.code === "nothing_to_reset") {
    return t("accounts.toasts.nothingToReset");
  }
  return t("accounts.toasts.usageResetCompleted");
}

function createRedeemRequestId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `dashboard-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/**
 * Account mutation actions without the polling query.
 * Use this when you need account actions but already have account data
 * from another source (e.g. the dashboard overview query).
 */
export function useAccountMutations() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const usageResetRedeemRequestRef = useRef<{
    accountId: string;
    redeemRequestId: string;
  } | null>(null);

  const importMutation = useMutation({
    mutationFn: importAccount,
    onSuccess: () => {
      toast.success(t("accounts.toasts.imported"));
      void invalidateAccountRelatedQueries(queryClient);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.importFailed"));
    },
  });

  const pauseMutation = useMutation({
    mutationFn: pauseAccount,
    onSuccess: () => {
      toast.success(t("accounts.toasts.paused"));
      void invalidateAccountRelatedQueries(queryClient);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.pauseFailed"));
    },
  });

  const resumeMutation = useMutation({
    mutationFn: reactivateAccount,
    onSuccess: () => {
      toast.success(t("accounts.toasts.resumed"));
      void invalidateAccountRelatedQueries(queryClient);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.resumeFailed"));
    },
  });

  const setAliasMutation = useMutation({
    mutationFn: ({ accountId, alias }: { accountId: string; alias: string | null }) =>
      setAccountAlias(accountId, alias),
    onSuccess: () => {
      toast.success(t("accounts.toasts.aliasUpdated"));
      void invalidateAccountRelatedQueries(queryClient);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.aliasUpdateFailed"));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: ({ accountId, deleteHistory }: { accountId: string; deleteHistory: boolean }) =>
      deleteAccount(accountId, deleteHistory),
    onSuccess: () => {
      toast.success(t("accounts.toasts.deleted"));
      void invalidateAccountRelatedQueries(queryClient);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.deleteFailed"));
    },
  });

  const probeMutation = useMutation({
    mutationFn: ({ accountId, model }: { accountId: string; model?: string }) =>
      probeAccount(accountId, model ? { model } : undefined),
    onSuccess: (_data, variables) => {
      toast.success(t("accounts.toasts.probed"));
      void invalidateAccountRelatedQueries(queryClient, variables.accountId);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.probeFailed"));
    },
  });

  const warmupMutation = useMutation({
    mutationFn: ({ accountId }: { accountId: string }) => warmupAccount(accountId),
    onSuccess: (data) => {
      if (data.success) {
        toast.success(t("accounts.toasts.warmupSucceeded"));
        return;
      }
      toast.error(
        t("accounts.toasts.warmupFailed", {
          message: data.errorMessage ?? data.errorCode ?? t("accounts.toasts.warmupRequestFailed"),
        }),
      );
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.warmupRequestFailed"));
    },
    onSettled: (_data, _error, variables) => {
      void Promise.all([
        invalidateAccountRelatedQueries(queryClient, variables.accountId),
        queryClient.invalidateQueries({ queryKey: ["dashboard", "request-logs"] }),
      ]);
    },
  });

  const usageResetMutation = useMutation({
    mutationFn: ({ accountId }: { accountId: string }) => {
      if (usageResetRedeemRequestRef.current?.accountId !== accountId) {
        usageResetRedeemRequestRef.current = {
          accountId,
          redeemRequestId: createRedeemRequestId(),
        };
      }
      return consumeAccountUsageResetCredit(accountId, {
        redeemRequestId: usageResetRedeemRequestRef.current.redeemRequestId,
      });
    },
    onSuccess: async (data, variables) => {
      usageResetRedeemRequestRef.current = null;
      await invalidateAccountRelatedQueries(queryClient, variables.accountId);
      toast.success(usageResetToastMessage(data, t));
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.usageResetFailed"));
    },
  });

  const limitWarmupMutation = useMutation({
    mutationFn: ({ accountId, enabled }: { accountId: string; enabled: boolean }) =>
      updateAccountLimitWarmup(accountId, enabled),
    onSuccess: (data) => {
      toast.success(data.enabled ? t("accounts.toasts.limitWarmupEnabled") : t("accounts.toasts.limitWarmupDisabled"));
      void invalidateAccountRelatedQueries(queryClient);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.limitWarmupUpdateFailed"));
    },
  });

  const routingPolicyMutation = useMutation({
    mutationFn: ({
      accountId,
      routingPolicy,
    }: {
      accountId: string;
      routingPolicy: AccountRoutingPolicy;
    }) => updateAccountRoutingPolicy(accountId, routingPolicy),
    onSuccess: (data) => {
      const label =
        data.routingPolicy === "normal" ? "normal" : data.routingPolicy.replace("_", "-");
      toast.success(t("accounts.toasts.routingPolicySet", { label }));
      void invalidateAccountRelatedQueries(queryClient);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.routingPolicyUpdateFailed"));
    },
  });

  const scheduleMutation = useMutation({
    mutationFn: ({ accountId, schedule }: { accountId: string; schedule: AccountSchedule | null }) =>
      updateAccountSchedule(accountId, schedule),
    // Awaits the account list only, so the card leaves its draft once the stored
    // schedule is back without waiting for queries that reach the upstream.
    onSuccess: async (data) => {
      toast.success(t(data.schedule ? "accounts.toasts.scheduleSaved" : "accounts.toasts.scheduleRemoved"));
      void queryClient.invalidateQueries({ queryKey: ["dashboard", "overview"] });
      await queryClient.invalidateQueries({ queryKey: ["accounts", "list"] });
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.scheduleUpdateFailed"));
    },
  });

  const quotaReserveMutation = useMutation({
    mutationFn: ({ accountId, reserve }: { accountId: string; reserve: AccountQuotaReserve }) =>
      updateAccountQuotaReserve(accountId, reserve),
    // Awaits the account list only, for the same reason as the schedule above.
    onSuccess: async () => {
      toast.success(t("accounts.toasts.quotaReserveSaved"));
      void queryClient.invalidateQueries({ queryKey: ["dashboard", "overview"] });
      await queryClient.invalidateQueries({ queryKey: ["accounts", "list"] });
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.quotaReserveUpdateFailed"));
    },
  });

  const exportAuthMutation = useMutation({
    mutationFn: exportAccountAuth,
    onSuccess: () => {
      toast.success(t("accounts.toasts.exported"));
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.exportFailed"));
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ accountId, securityWorkAuthorized }: { accountId: string; securityWorkAuthorized: boolean }) =>
      updateAccount(accountId, { securityWorkAuthorized }),
    onSuccess: () => {
      toast.success(t("accounts.toasts.updated"));
      void invalidateAccountRelatedQueries(queryClient);
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.updateFailed"));
    },
  });

  const resetCreditConsumeMutation = useMutation({
    mutationFn: ({ accountId, redeemRequestId }: { accountId: string; redeemRequestId?: string }) =>
      consumeRateLimitResetCredit(accountId, redeemRequestId ? { redeemRequestId } : undefined),
    onSuccess: (data) => {
      const resetCount = data.windowsReset ?? 0;
      toast.success(
        t("accounts.toasts.rateLimitWindowsReset", { count: resetCount }),
      );
      void queryClient.invalidateQueries({ queryKey: ["accounts", "list"] });
      void queryClient.invalidateQueries({ queryKey: ["accounts", "trends"] });
      void queryClient.invalidateQueries({ queryKey: ["accounts", "reset-credits"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard", "overview"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard", "projections"] });
    },
    onError: (error: Error) => {
      toast.error(error.message || t("accounts.toasts.resetCreditRedeemFailed"));
    },
  });

  return {
    importMutation,
    pauseMutation,
    resumeMutation,
    setAliasMutation,
    deleteMutation,
    probeMutation,
    warmupMutation,
    usageResetMutation,
    exportAuthMutation,
    limitWarmupMutation,
    routingPolicyMutation,
    scheduleMutation,
    quotaReserveMutation,
    updateMutation,
    resetCreditConsumeMutation,
  };
}

export function useRateLimitResetCredits(
  accountId: string | null,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["accounts", "reset-credits", accountId],
    queryFn: () => getRateLimitResetCredits(accountId as string),
    enabled: enabled && !!accountId,
    staleTime: 0,
  });
}

export function useAccountTrends(accountId: string | null) {
  return useQuery({
    queryKey: ["accounts", "trends", accountId],
    queryFn: () => getAccountTrends(accountId!),
    enabled: !!accountId,
    staleTime: 5 * 60_000,
    refetchInterval: 5 * 60_000,
    refetchIntervalInBackground: false,
  });
}

export function useAccountUsageResetCredits(accountId: string | null) {
  return useQuery({
    queryKey: ["accounts", "usage-reset-credits", accountId],
    queryFn: () => getAccountUsageResetCredits(accountId!),
    enabled: !!accountId,
    staleTime: 60_000,
  });
}

export function useAccounts() {
  const { data, error, isFetching, isLoading, isPending, isSuccess, refetch } = useQuery({
    queryKey: ["accounts", "list"],
    queryFn: listAccounts,
    select: (data) => data.accounts,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  });
  const accountsQuery = { data, error, isFetching, isLoading, isPending, isSuccess, refetch };

  const mutations = useAccountMutations();

  return { accountsQuery, ...mutations };
}
