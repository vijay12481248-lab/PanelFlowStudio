import React from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@panelflow/api-client";
import { Chip, PageHeader, Tabs } from "@panelflow/ui-v2";
import { useEngine } from "../../app/providers";
import { AgentsTab, BudgetTab } from "./AgentsBudgetTabs";
import { AutonomousTab } from "./AutonomousTab";
import { BriefsTab } from "./BriefsTab";
import { InboxTab } from "./InboxTab";
import { ProvidersTab } from "./ProvidersTab";

const TABS = [
  { value: "inbox", label: "Inbox" },
  { value: "autonomous", label: "Autonomous Viral" },
  { value: "briefs", label: "Briefs" },
  { value: "agents", label: "Agents" },
  { value: "providers", label: "Providers" },
  { value: "budget", label: "Budget & tokens" },
];

/** The manager's desk: decide what the crew asks, send it a topic, see who did what and what it cost. */
export const TeamScreen: React.FC = () => {
  const { connected } = useEngine();
  const [tab, setTab] = React.useState("inbox");
  const pending = useQuery({ queryKey: ["team", "inbox", false], queryFn: () => api.teamInbox("pending"), enabled: connected, refetchInterval: 5000 });
  return (
    <div className="grid gap-4 p-4">
      <PageHeader
        title="Team"
        meta={<>
          <span>Nine roles make the video; you decide.</span>
          {pending.data && <Chip tone={pending.data.length > 0 ? "warn" : "ok"}>{pending.data.length} waiting for you</Chip>}
        </>}
      />
      <Tabs value={tab} onValueChange={setTab} tabs={TABS}>
        {tab === "inbox" && <InboxTab />}
        {tab === "autonomous" && <AutonomousTab />}
        {tab === "briefs" && <BriefsTab />}
        {tab === "agents" && <AgentsTab />}
        {tab === "providers" && <ProvidersTab />}
        {tab === "budget" && <BudgetTab />}
      </Tabs>
    </div>
  );
};
