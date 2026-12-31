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
| Manage templates | [Template library](src/pages/DeviceTemplateLibraryPage.tsx), [creation wizard](src/features/device-templates/components/TemplateWizard.tsx) and [version comparison](src/pages/DeviceTemplateComparePage.tsx) |
| Update one device | [Template tab](src/features/device-templates/components/DeviceTemplateTab.tsx), [upgrade preview](src/features/device-templates/components/TemplateUpgradeDialog.tsx) and [rollback dialog](src/features/device-templates/components/TemplateRollbackDialog.tsx) |
| Visualise readings | [Dashboard builder](src/pages/DashboardBuilder.tsx) and [live telemetry](src/features/telemetry/components/DeviceLiveTelemetryTab.tsx) |
| Monitor conditions | [Rule builder](src/pages/RuleBuilder.tsx) and [alert centre](src/pages/AlertCenter.tsx) |

## Review a template change

Open `/device-templates` to compare versions. To see how an upgrade would affect a particular printer, open **Device Details → Template → Check for Updates**. Review the sensor changes, register allocation and device connection settings before approving an upgrade.

Use [configuration history](src/features/device-templates/components/TemplateConfigurationHistory.tsx) to review snapshots and preview a rollback. After applying a change, [verify the gateway profile and new readings](../docs/README.md#verify-the-edge-connection) separately.

## Test template forms

From `frontend/`, use Node.js 24 to run the [validation](src/features/device-templates/utils/templateValidation.test.ts) and [sensor payload](src/features/device-templates/utils/templateSensorPayload.test.ts) tests. These 19 cases cover register allocation, field validation and the data sent to the API.

```sh
node --test src/features/device-templates/utils/templateValidation.test.ts src/features/device-templates/utils/templateSensorPayload.test.ts
```
