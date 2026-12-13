import { ControlGate } from "@/components/control-gate";
import { MonitoringPanel } from "@/components/platform/monitoring-panel";

/** Health > Monitoring: Grafana Cloud's alert rules and checks (it was Settings > Monitoring). */
export default function MonitoringPage() {
  return (
    <ControlGate title="settings.tab.monitoring" sub="health.monitoring.sub">
      <MonitoringPanel />
    </ControlGate>
  );
}
