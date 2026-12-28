# LocalIoTCloud web console

[Project overview](../README.md) · [Backend setup](../backend/README.md) · [Development progress](../docs/README.md)

The React and TypeScript console lets operators set up gateways, inspect individual sensors, build dashboards and export telemetry. The [route definitions](src/routes/routes.tsx) show which screens are available in this checkout.

## Run locally

From the repository root, use a Node.js version compatible with the locked Vite and React tooling, such as Node.js 22.12 or later in the 22.x series.

```sh
cd frontend
npm ci
npm run dev
```

Open the URL printed by Vite. The default port is `5174`. The [development proxy](vite.config.ts) forwards `/api` requests and WebSocket connections under that path to `http://127.0.0.1:8000`. Use the [backend guide](../backend/README.md) to start the API and telemetry worker.

| Command in `frontend/` | Purpose |
| --- | --- |
| `npm run lint` | Check the source with Oxlint. |
| `npm run build` | Run the TypeScript build followed by Vite. |
| `npm run preview` | Preview the compiled web client. |

## Investigate a missing temperature reading

With an authorised test account, select a device in the correct project. A gateway heartbeat can be current even when the attached printer has stopped responding.

1. **Check both connections.** In [Device Details](src/pages/DeviceDetails.tsx), open the [connectivity view](src/features/devices/components/DeviceConnectivityTab.tsx). Compare the gateway's connection to the server with the equipment connection.
2. **Check live data.** The [live telemetry panel](src/features/telemetry/components/DeviceLiveTelemetryTab.tsx) shows WebSocket status and sensor readings. A connected browser only confirms that the display has a connection.
3. **Compare timestamps.** Use [Telemetry History](src/pages/TelemetryHistory.tsx) to find the most recent valid sample. A failed read should leave the last valid temperature intact.
4. **Review the outcome.** Check [alerts](src/pages/AlertCenter.tsx) for matching rules and use [reports](src/pages/reports/Reports.tsx) to inspect the relevant time range.

The [Modbus regression test](../backend/tests/test_phase5_modbus_tcp.py) reproduces the gateway-online and equipment-offline case.

## Find a screen

| Workflow | Entry points |
| --- | --- |
| Register a device | [Enrollment tokens](src/pages/EnrollmentTokens.tsx) and [enrollment history](src/pages/EnrollmentHistory.tsx) |
| Configure equipment | [Gateway details](src/pages/GatewayDetails.tsx) and [device provisioning](src/features/device-provisioning/components/DeviceProvisioningTab.tsx) |
| Visualise readings | [Dashboard builder](src/pages/DashboardBuilder.tsx) and [live telemetry](src/features/telemetry/components/DeviceLiveTelemetryTab.tsx) |
| Monitor conditions | [Rule builder](src/pages/RuleBuilder.tsx) and [alert centre](src/pages/AlertCenter.tsx) |

The template management screens belong to a later local development phase. See the [template progress table](../docs/README.md#device-template-progress) for the boundary between the published code and the local build.
