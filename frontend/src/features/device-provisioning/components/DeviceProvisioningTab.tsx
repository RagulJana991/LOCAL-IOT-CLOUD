import React, { useState } from 'react';
import { CheckCircle2, Cpu, Factory, Layers, Play, Radio, ShieldCheck, Sliders } from 'lucide-react';
import { ConnectionConfiguration } from './ConnectionConfiguration';
import { AgentStatus } from './AgentStatus';
import { HardwareDiscovery } from './HardwareDiscovery';
import { ProvisioningStatus } from './ProvisioningStatus';
import {
  useDeviceCapabilitiesQuery,
  useDeviceCredentialsQuery,
  useDeviceDetailsQuery,
  useProvisionVesDeviceMutation,
} from '../../devices/hooks/useDevices';

interface DeviceProvisioningTabProps {
  deviceId: string;
}

export const DeviceProvisioningTab: React.FC<DeviceProvisioningTabProps> = ({ deviceId }) => {
  const { data: device } = useDeviceDetailsQuery(deviceId);
  const { data: credentials } = useDeviceCredentialsQuery(deviceId);
  const { data: capData } = useDeviceCapabilitiesQuery(deviceId);
  const vesProvisionMutation = useProvisionVesDeviceMutation(deviceId);

  const [brokerHost, setBrokerHost] = useState('localhost');
  const [brokerPort, setBrokerPort] = useState(8883);
  const [useTls, setUseTls] = useState(true);
  const [samplingInterval, setSamplingInterval] = useState(5);
  const [simulationProfile, setSimulationProfile] = useState('default');
  const [lastVesResult, setLastVesResult] = useState<any>(null);

  const managementMethod = device?.management_method || 'MANUAL';
  const deviceCategory = device?.device_category || 'UNCLASSIFIED';
  const activeCred = credentials?.find((c: any) => c.is_active);

  // 1. VES-Managed Virtual Device Workflow (no SSH)
  if (managementMethod === 'VES_MANAGED' || deviceCategory === 'VIRTUAL') {
    const steps = [
      { id: 1, title: 'Register virtual hardware', done: Boolean(device) },
      { id: 2, title: 'Configure MQTT / protocol credential reference', done: Boolean(activeCred) },
      { id: 3, title: 'Map registered virtual sensors', done: Boolean(lastVesResult?.mapped_sensors?.length || capData?.explicitly_declared) },
      { id: 4, title: 'Deploy simulation configuration to VES', done: Boolean(lastVesResult || device?.virtual_config) },
      { id: 5, title: 'Declare VES command capabilities', done: Boolean(capData?.capabilities?.length) },
    ];

    const handleProvisionVes = async (e: React.FormEvent) => {
      e.preventDefault();
      const res = await vesProvisionMutation.mutateAsync({
        broker_host: brokerHost,
        broker_port: brokerPort,
        use_tls: useTls,
        sampling_interval_sec: samplingInterval,
        simulation_profile: simulationProfile,
      });
      setLastVesResult(res);
    };

    return (
      <div className="space-y-6 animate-in fade-in duration-300">
        <div className="bg-gradient-to-r from-slate-900 via-blue-950 to-slate-900 text-white rounded-2xl p-6 shadow-md border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1">
            <h2 className="text-lg font-extrabold tracking-tight flex items-center gap-2">
              <Cpu className="w-5 h-5 text-blue-400" />
              Virtual Device Provisioning (VES-Managed)
            </h2>
            <p className="text-xs text-slate-300">
              Virtual devices push telemetry directly over {device?.connectivity_protocol || 'MQTT'} using device credentials. SSH access, Linux daemon installation, and physical bus discovery are not required.
            </p>
          </div>
          <span className="px-3 py-1 rounded-full text-xs font-bold bg-blue-500/20 text-blue-200 border border-blue-400/30 shrink-0">
            No SSH Required
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Stepper Checklist */}
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-xs space-y-4">
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Layers className="w-4 h-4 text-blue-600" />
              VES Provisioning Workflow
            </h3>
            <div className="space-y-3">
              {steps.map((step) => (
                <div
                  key={step.id}
                  className="flex items-center justify-between p-3 rounded-xl border border-slate-100 bg-slate-50"
                >
                  <div className="flex items-center gap-3">
                    <span
                      className={`w-6 h-6 rounded-full text-xs font-bold flex items-center justify-center ${
                        step.done ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-200 text-slate-600'
                      }`}
                    >
                      {step.done ? <CheckCircle2 className="w-4 h-4" /> : step.id}
                    </span>
                    <span className="text-sm font-medium text-slate-800">{step.title}</span>
                  </div>
                  <span className={`text-xs font-semibold ${step.done ? 'text-emerald-600' : 'text-slate-400'}`}>
                    {step.done ? 'Ready' : 'Pending'}
                  </span>
                </div>
              ))}
            </div>
            {activeCred && (
              <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 shrink-0" />
                <span>
                  Active credential reference: <strong className="font-mono">{activeCred.key_id}</strong>
                </span>
              </div>
            )}
          </div>

          {/* VES Simulation Configuration Form */}
          <form onSubmit={handleProvisionVes} className="bg-white rounded-2xl border border-slate-200 p-6 shadow-xs space-y-4">
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Sliders className="w-4 h-4 text-blue-600" />
              Deploy VES Simulation Profile
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <label className="font-semibold text-slate-700 block mb-1">Broker / Ingest Host</label>
                <input
                  type="text"
                  value={brokerHost}
                  onChange={(e) => setBrokerHost(e.target.value)}
                  className="w-full h-10 px-3 border border-slate-200 rounded-lg text-sm"
                />
              </div>
              <div>
                <label className="font-semibold text-slate-700 block mb-1">Broker Port</label>
                <input
                  type="number"
                  value={brokerPort}
                  onChange={(e) => setBrokerPort(Number(e.target.value))}
                  className="w-full h-10 px-3 border border-slate-200 rounded-lg text-sm"
                />
              </div>
              <div>
                <label className="font-semibold text-slate-700 block mb-1">Sampling Interval (sec)</label>
                <input
                  type="number"
                  min={1}
                  max={3600}
                  value={samplingInterval}
                  onChange={(e) => setSamplingInterval(Number(e.target.value))}
                  className="w-full h-10 px-3 border border-slate-200 rounded-lg text-sm"
                />
              </div>
              <div>
                <label className="font-semibold text-slate-700 block mb-1">Simulation Profile</label>
                <input
                  type="text"
                  value={simulationProfile}
                  onChange={(e) => setSimulationProfile(e.target.value)}
                  className="w-full h-10 px-3 border border-slate-200 rounded-lg text-sm"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs font-semibold text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={useTls}
                onChange={(e) => setUseTls(e.target.checked)}
                className="rounded border-slate-300"
              />
              Enable TLS transport security (Port 8883)
            </label>

            <button
              type="submit"
              disabled={vesProvisionMutation.isPending}
              className="w-full py-2.5 px-4 bg-[#2563EB] hover:bg-blue-700 text-white rounded-xl text-sm font-semibold flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
            >
              <Play className="w-4 h-4" />
              <span>{vesProvisionMutation.isPending ? 'Provisioning Virtual Device...' : 'Provision Virtual Device'}</span>
            </button>

            {lastVesResult && (
              <div className="p-3 rounded-xl bg-blue-50 border border-blue-200 text-xs text-blue-900 space-y-1">
                <div className="font-bold">VES Provisioning Completed</div>
                <div>Topic: <span className="font-mono">{lastVesResult.telemetry_topic}</span></div>
                <div>Mapped sensors: {lastVesResult.mapped_sensors?.join(', ') || 'None'}</div>
                <div>Capabilities enabled: {lastVesResult.capabilities_registered?.join(', ')}</div>
              </div>
            )}
          </form>
        </div>
      </div>
    );
  }

  // 2. Linux / SSH-Managed Workflow (retained full SSH provisioning)
  if (managementMethod === 'SSH_MANAGED' || deviceCategory === 'LINUX') {
    return (
      <div className="space-y-6 animate-in fade-in duration-300">
        <div className="bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 text-white rounded-2xl p-6 shadow-md border border-slate-800 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="space-y-1">
            <h2 className="text-lg font-extrabold tracking-tight flex items-center gap-2">
              <Radio className="w-5 h-5 text-blue-400 animate-pulse" />
              Linux Edge Provisioning &amp; Hardware Discovery
            </h2>
            <p className="text-xs text-slate-300">
              Configure remote SSH connection, detect edge daemon, scan attached sensor buses, and execute full device provisioning.
            </p>
          </div>
        </div>

        <ConnectionConfiguration deviceId={deviceId} />
        <AgentStatus deviceId={deviceId} />
        <HardwareDiscovery deviceId={deviceId} />
        <ProvisioningStatus deviceId={deviceId} />
      </div>
    );
  }

  // 3. Embedded / Industrial / Manual Workflows (no forced SSH!)
  return (
    <div className="space-y-6 animate-in fade-in duration-300">
      <div className="bg-gradient-to-r from-slate-900 via-slate-800 to-slate-900 text-white rounded-2xl p-6 shadow-md border border-slate-700 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <h2 className="text-lg font-extrabold tracking-tight flex items-center gap-2">
            <Factory className="w-5 h-5 text-amber-400" />
            {deviceCategory} Device Provisioning ({managementMethod})
          </h2>
          <p className="text-xs text-slate-300">
            This device uses {managementMethod} management over {device?.connectivity_protocol || 'MQTT'}. SSH credentials and Linux edge agent installation are not required.
          </p>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-xs space-y-3">
        <h3 className="text-sm font-bold text-slate-900">Onboarding Steps</h3>
        <ol className="list-decimal list-inside space-y-2 text-sm text-slate-700">
          <li>Verify device identity and classification in the Overview tab.</li>
          <li>Use the <strong>Connectivity</strong> tab to configure {device?.connectivity_protocol || 'protocol'} transport settings and select an active credential reference.</li>
          <li>Deploy firmware/configuration externally or via your industrial gateway ({device?.gateway_transport_protocol || 'direct transport'}).</li>
          <li>Confirm live telemetry arrival in the <strong>Live Telemetry</strong> tab.</li>
        </ol>
      </div>
    </div>
  );
};
