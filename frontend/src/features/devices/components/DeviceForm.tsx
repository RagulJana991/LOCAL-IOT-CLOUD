import React, { useEffect } from 'react';
import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import {
  Cpu,
  X,
  Tag,
  Radio,
  FileText,
  ChevronDown,
  Building,
  Hash,
  Network,
  Wrench
} from 'lucide-react';
import type { DeviceBase } from '../types';

const schema = z.object({
  code: z.string().min(2, 'Code must be at least 2 characters').max(20, 'Code too long'),
  name: z.string().min(3, 'Name must be at least 3 characters').max(150, 'Name too long'),
  description: z.string().max(500, 'Description too long').optional().or(z.literal('')),
  device_type: z.string().max(50).optional().or(z.literal('')),
  device_category: z.enum(['VIRTUAL', 'EMBEDDED', 'LINUX', 'INDUSTRIAL', 'UNCLASSIFIED']),
  management_method: z.enum(['VES_MANAGED', 'SSH_MANAGED', 'GATEWAY_MANAGED', 'EXTERNALLY_MANAGED', 'MANUAL']),
  connectivity_protocol: z.enum(['MQTT', 'HTTP', 'COAP', 'WEBSOCKET', 'MODBUS_TCP', 'MODBUS_RTU', 'OPC_UA']),
  gateway_transport_protocol: z.enum(['', 'MQTT', 'HTTP', 'COAP', 'WEBSOCKET']).optional(),
  communication_mode: z.enum(['PUSH', 'POLLING']),
  manufacturer: z.string().max(100).optional().or(z.literal('')),
  model: z.string().max(100).optional().or(z.literal('')),
  serial_number: z.string().max(100).optional().or(z.literal('')),
  firmware_version: z.string().max(50).optional().or(z.literal('')),
  hardware_version: z.string().max(50).optional().or(z.literal('')),
  mac_address: z.string().max(17).optional().or(z.literal('')),
  ip_address: z.string().max(45).optional().or(z.literal('')),
  status: z.enum(['ACTIVE', 'INACTIVE', 'SUSPENDED', 'TRIAL', 'EXPIRED']),
});

type FormValues = z.infer<typeof schema>;

interface DeviceFormProps {
  open: boolean;
  device?: Partial<DeviceBase> | null;
  submitting?: boolean;
  onClose: () => void;
  onSubmit: (values: any) => void;
}

export const DeviceForm: React.FC<DeviceFormProps> = ({
  open,
  device,
  submitting = false,
  onClose,
  onSubmit,
}) => {
  const isEdit = !!(device && device.code);

  const {
    control,
    handleSubmit,
    reset,
    watch,
    setValue,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    mode: 'onChange',
    defaultValues: {
      code: '',
      name: '',
      description: '',
      device_type: 'sensor_node',
      device_category: 'UNCLASSIFIED',
      management_method: 'MANUAL',
      connectivity_protocol: 'MQTT',
      gateway_transport_protocol: '',
      communication_mode: 'PUSH',
      manufacturer: '',
      model: '',
      serial_number: '',
      firmware_version: '',
      hardware_version: '',
      mac_address: '',
      ip_address: '',
      status: 'ACTIVE',
    },
  });

  const watchedProtocol = watch('connectivity_protocol');

  useEffect(() => {
    if (!open) return;
    reset(
      device
        ? {
            code: device.code ?? '',
            name: device.name ?? '',
            description: device.description ?? '',
            device_type: device.device_type ?? 'sensor_node',
            device_category: device.device_category ?? 'UNCLASSIFIED',
            management_method: device.management_method ?? 'MANUAL',
            connectivity_protocol: device.connectivity_protocol ?? 'MQTT',
            gateway_transport_protocol: (device.gateway_transport_protocol as any) ?? '',
            communication_mode: device.communication_mode ?? 'PUSH',
            manufacturer: device.manufacturer ?? '',
            model: device.model ?? '',
            serial_number: device.serial_number ?? '',
            firmware_version: device.firmware_version ?? '',
            hardware_version: device.hardware_version ?? '',
            mac_address: device.mac_address ?? '',
            ip_address: device.ip_address ?? '',
            status: ((device as any).status as any) ?? 'ACTIVE',
          }
        : {
            code: '',
            name: '',
            description: '',
            device_type: 'sensor_node',
            device_category: 'UNCLASSIFIED',
            management_method: 'MANUAL',
            connectivity_protocol: 'MQTT',
            gateway_transport_protocol: '',
            communication_mode: 'PUSH',
            manufacturer: '',
            model: '',
            serial_number: '',
            firmware_version: '',
            hardware_version: '',
            mac_address: '',
            ip_address: '',
            status: 'ACTIVE',
          }
    );
  }, [open, device, reset]);

  const handleFormSubmit = (values: FormValues) => {
    onSubmit({
      ...values,
      gateway_transport_protocol: values.gateway_transport_protocol || null,
    });
  };

  if (!open) return null;

  return (
    <div 
      className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm animate-in fade-in duration-200"
      role="dialog"
      aria-modal="true"
      aria-labelledby="device-modal-title"
    >
      {/* Modal Container */}
      <div className="relative w-full max-w-[760px] max-h-[90vh] bg-white rounded-[16px] shadow-2xl flex flex-col overflow-hidden animate-in zoom-in-95 duration-200 border border-slate-100 font-sans text-slate-800">
        
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-5 border-b border-slate-100 bg-white">
          <div className="flex items-center gap-3.5">
            <div className="w-11 h-11 rounded-xl bg-blue-50 text-[#2563EB] flex items-center justify-center border border-blue-100 shadow-xs">
              <Cpu className="w-6 h-6" />
            </div>
            <div>
              <h2 id="device-modal-title" className="text-xl font-bold text-slate-900 tracking-tight">
                {isEdit ? 'Edit Device' : 'Create Device'}
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Register end-device hardware nodes and telemetry mapping.
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            disabled={submitting}
            className="w-9 h-9 rounded-lg flex items-center justify-center text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-all cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Scrollable Form Content */}
        <form id="device-form" onSubmit={handleSubmit(handleFormSubmit)} className="flex-1 overflow-y-auto p-6 bg-[#F8FAFC] space-y-5">

          {/* Device Classification & Connectivity Profile */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3">
            <div className="text-xs font-bold text-slate-800 uppercase tracking-wider">
              Classification &amp; Connectivity Profile
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Controller
                name="device_category"
                control={control}
                render={({ field }) => (
                  <div className="flex flex-col gap-1">
                    <label className="text-xs font-semibold text-slate-700">Device Category</label>
                    <select
                      {...field}
                      onChange={(e) => {
                        const cat = e.target.value as FormValues['device_category'];
                        field.onChange(cat);
                        if (!isEdit) {
                          if (cat === 'VIRTUAL') {
                            setValue('management_method', 'VES_MANAGED');
                            setValue('connectivity_protocol', 'MQTT');
                            setValue('communication_mode', 'PUSH');
                          } else if (cat === 'LINUX') {
                            setValue('management_method', 'SSH_MANAGED');
                          } else if (cat === 'INDUSTRIAL') {
                            setValue('management_method', 'GATEWAY_MANAGED');
                            setValue('connectivity_protocol', 'MODBUS_TCP');
                            setValue('communication_mode', 'POLLING');
                          } else if (cat === 'EMBEDDED') {
                            setValue('management_method', 'EXTERNALLY_MANAGED');
                            setValue('connectivity_protocol', 'MQTT');
                            setValue('communication_mode', 'PUSH');
                          }
                        }
                      }}
                      className="w-full h-[42px] px-3 bg-white border border-[#DCE3EA] rounded-[10px] text-xs font-medium text-slate-900 outline-none focus:border-[#2563EB]"
                    >
                      <option value="UNCLASSIFIED">Unclassified (Legacy Default)</option>
                      <option value="VIRTUAL">Virtual Device (VES)</option>
                      <option value="EMBEDDED">Embedded / Microcontroller</option>
                      <option value="LINUX">Managed Linux Edge</option>
                      <option value="INDUSTRIAL">Industrial PLC / Instrument</option>
                    </select>
                  </div>
                )}
              />

              <Controller
                name="management_method"
                control={control}
                render={({ field }) => (
                  <div className="flex flex-col gap-1">
                    <label className="text-xs font-semibold text-slate-700">Management Method</label>
                    <select
                      {...field}
                      className="w-full h-[42px] px-3 bg-white border border-[#DCE3EA] rounded-[10px] text-xs font-medium text-slate-900 outline-none focus:border-[#2563EB]"
                    >
                      <option value="MANUAL">Manual</option>
                      <option value="VES_MANAGED">VES Managed (Virtual Simulation)</option>
                      <option value="SSH_MANAGED">SSH Managed (Linux + Edge Agent)</option>
                      <option value="GATEWAY_MANAGED">Gateway Managed</option>
                      <option value="EXTERNALLY_MANAGED">Externally Managed (Firmware/OTA)</option>
                    </select>
                  </div>
                )}
              />

              <Controller
                name="connectivity_protocol"
                control={control}
                render={({ field }) => (
                  <div className="flex flex-col gap-1">
                    <label className="text-xs font-semibold text-slate-700">Connectivity Protocol</label>
                    <select
                      {...field}
                      onChange={(e) => {
                        const proto = e.target.value as FormValues['connectivity_protocol'];
                        field.onChange(proto);
                        if (proto === 'MODBUS_TCP' || proto === 'MODBUS_RTU' || proto === 'OPC_UA') {
                          setValue('communication_mode', 'POLLING');
                        } else {
                          setValue('communication_mode', 'PUSH');
                        }
                      }}
                      className="w-full h-[42px] px-3 bg-white border border-[#DCE3EA] rounded-[10px] text-xs font-medium text-slate-900 outline-none focus:border-[#2563EB]"
                    >
                      <option value="MQTT">MQTT (Operational)</option>
                      <option value="HTTP">HTTP / HTTPS (Operational)</option>
                      <option value="COAP">CoAP (Operational)</option>
                      <option value="WEBSOCKET">WebSocket (Operational)</option>
                      <option value="MODBUS_TCP">Modbus TCP (Config Schema Only)</option>
                      <option value="MODBUS_RTU">Modbus RTU (Not Supported Yet)</option>
                      <option value="OPC_UA">OPC UA (Not Supported Yet)</option>
                    </select>
                  </div>
                )}
              />

              <Controller
                name="communication_mode"
                control={control}
                render={({ field }) => (
                  <div className="flex flex-col gap-1">
                    <label className="text-xs font-semibold text-slate-700">Communication Mode</label>
                    <select
                      {...field}
                      className="w-full h-[42px] px-3 bg-white border border-[#DCE3EA] rounded-[10px] text-xs font-medium text-slate-900 outline-none focus:border-[#2563EB]"
                    >
                      <option value="PUSH">PUSH (Device publishes)</option>
                      <option value="POLLING">POLLING (Gateway/Server polls)</option>
                    </select>
                  </div>
                )}
              />

              {(watchedProtocol === 'MODBUS_TCP' || watchedProtocol === 'MODBUS_RTU' || watchedProtocol === 'OPC_UA') && (
                <Controller
                  name="gateway_transport_protocol"
                  control={control}
                  render={({ field }) => (
                    <div className="flex flex-col gap-1 sm:col-span-2">
                      <label className="text-xs font-semibold text-slate-700">
                        Gateway-to-Cloud Transport Protocol
                      </label>
                      <select
                        {...field}
                        className="w-full h-[42px] px-3 bg-white border border-[#DCE3EA] rounded-[10px] text-xs font-medium text-slate-900 outline-none focus:border-[#2563EB]"
                      >
                        <option value="">None / Direct</option>
                        <option value="MQTT">MQTT (Gateway forwards readings via MQTT)</option>
                        <option value="HTTP">HTTP</option>
                        <option value="COAP">CoAP</option>
                        <option value="WEBSOCKET">WebSocket</option>
                      </select>
                    </div>
                  )}
                />
              )}
            </div>
          </div>
          
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {/* Code */}
            <Controller
              name="code"
              control={control}
              render={({ field, fieldState }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    Device Code <span className="text-rose-500">*</span>
                  </label>
                  <div className="relative flex items-center">
                    <Tag className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <input
                      {...field}
                      type="text"
                      disabled={isEdit}
                      placeholder="e.g. DEV_SENSOR_01"
                      className={`w-full h-[48px] pl-10 pr-4 bg-white border ${
                        isEdit ? 'bg-slate-100 text-slate-500 cursor-not-allowed border-slate-200' :
                        fieldState.error 
                          ? 'border-rose-400 focus:border-rose-500 focus:ring-4 focus:ring-rose-50' 
                          : 'border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50'
                      } rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all`}
                    />
                  </div>
                  {fieldState.error && !isEdit && (
                    <span className="text-[11px] font-medium text-rose-500">{fieldState.error.message}</span>
                  )}
                </div>
              )}
            />

            {/* Name */}
            <Controller
              name="name"
              control={control}
              render={({ field, fieldState }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    Device Name <span className="text-rose-500">*</span>
                  </label>
                  <div className="relative flex items-center">
                    <Cpu className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <input
                      {...field}
                      type="text"
                      placeholder="Enter device name"
                      className={`w-full h-[48px] pl-10 pr-4 bg-white border ${
                        fieldState.error 
                          ? 'border-rose-400 focus:border-rose-500 focus:ring-4 focus:ring-rose-50' 
                          : 'border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50'
                      } rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all`}
                    />
                  </div>
                  {fieldState.error && (
                    <span className="text-[11px] font-medium text-rose-500">{fieldState.error.message}</span>
                  )}
                </div>
              )}
            />

            {/* Device Type */}
            <Controller
              name="device_type"
              control={control}
              render={({ field }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    Device Type
                  </label>
                  <div className="relative flex items-center">
                    <Radio className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <select
                      {...field}
                      className="w-full h-[48px] pl-10 pr-8 bg-white border border-[#DCE3EA] rounded-[10px] text-sm font-medium text-slate-900 appearance-none focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 outline-none transition-all cursor-pointer"
                    >
                      <option value="sensor_node">⚡ Sensor Node</option>
                      <option value="actuator">⚙️ Actuator</option>
                      <option value="controller">🎛️ Controller</option>
                    </select>
                    <ChevronDown className="absolute right-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                  </div>
                </div>
              )}
            />

            {/* Status */}
            <Controller
              name="status"
              control={control}
              render={({ field }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    Status <span className="text-rose-500">*</span>
                  </label>
                  <div className="relative flex items-center">
                    <select
                      {...field}
                      className="w-full h-[48px] px-3.5 bg-white border border-[#DCE3EA] rounded-[10px] text-sm font-medium text-slate-900 appearance-none focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 outline-none transition-all cursor-pointer"
                    >
                      <option value="ACTIVE">🟢 Active</option>
                      <option value="TRIAL">🟠 Trial</option>
                      <option value="INACTIVE">🟠 Inactive</option>
                      <option value="SUSPENDED">🔴 Disabled (Suspended)</option>
                      <option value="EXPIRED">🔴 Expired</option>
                    </select>
                    <ChevronDown className="absolute right-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                  </div>
                </div>
              )}
            />

            {/* Manufacturer */}
            <Controller
              name="manufacturer"
              control={control}
              render={({ field }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    Manufacturer
                  </label>
                  <div className="relative flex items-center">
                    <Building className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <input
                      {...field}
                      type="text"
                      placeholder="e.g. Bosch, Siemens, Espressif"
                      className="w-full h-[48px] pl-10 pr-4 bg-white border border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all"
                    />
                  </div>
                </div>
              )}
            />

            {/* Model */}
            <Controller
              name="model"
              control={control}
              render={({ field }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    Model
                  </label>
                  <div className="relative flex items-center">
                    <Wrench className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <input
                      {...field}
                      type="text"
                      placeholder="e.g. ESP32-WROOM-32"
                      className="w-full h-[48px] pl-10 pr-4 bg-white border border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all"
                    />
                  </div>
                </div>
              )}
            />

            {/* Serial Number */}
            <Controller
              name="serial_number"
              control={control}
              render={({ field }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    Serial Number
                  </label>
                  <div className="relative flex items-center">
                    <Hash className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <input
                      {...field}
                      type="text"
                      placeholder="e.g. SN-882194-X"
                      className="w-full h-[48px] pl-10 pr-4 bg-white border border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all font-mono"
                    />
                  </div>
                </div>
              )}
            />

            {/* Firmware Version */}
            <Controller
              name="firmware_version"
              control={control}
              render={({ field }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    Firmware Version
                  </label>
                  <div className="relative flex items-center">
                    <Tag className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <input
                      {...field}
                      type="text"
                      placeholder="e.g. v1.2.0-ota"
                      className="w-full h-[48px] pl-10 pr-4 bg-white border border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all"
                    />
                  </div>
                </div>
              )}
            />

            {/* IP Address */}
            <Controller
              name="ip_address"
              control={control}
              render={({ field }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    IP Address
                  </label>
                  <div className="relative flex items-center">
                    <Network className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <input
                      {...field}
                      type="text"
                      placeholder="e.g. 192.168.1.150"
                      className="w-full h-[48px] pl-10 pr-4 bg-white border border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all font-mono"
                    />
                  </div>
                </div>
              )}
            />

            {/* MAC Address */}
            <Controller
              name="mac_address"
              control={control}
              render={({ field }) => (
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-semibold text-slate-700">
                    MAC Address
                  </label>
                  <div className="relative flex items-center">
                    <Tag className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                    <input
                      {...field}
                      type="text"
                      placeholder="e.g. 24:62:AB:33:C1:05"
                      className="w-full h-[48px] pl-10 pr-4 bg-white border border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all font-mono"
                    />
                  </div>
                </div>
              )}
            />
          </div>

          {/* Description */}
          <Controller
            name="description"
            control={control}
            render={({ field }) => (
              <div className="flex flex-col gap-1.5">
                <label className="text-xs font-semibold text-slate-700">
                  Description
                </label>
                <div className="relative">
                  <FileText className="absolute left-3.5 top-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
                  <textarea
                    {...field}
                    rows={3}
                    placeholder="Describe device location and sensor payload parameters..."
                    className="w-full pl-10 pr-4 pt-3 pb-3 bg-white border border-[#DCE3EA] focus:border-[#2563EB] focus:ring-4 focus:ring-blue-50 rounded-[10px] text-sm text-slate-900 placeholder:text-slate-400 outline-none transition-all resize-none min-h-[90px]"
                  />
                </div>
              </div>
            )}
          />

        </form>

        {/* Footer Actions */}
        <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-slate-100 bg-white">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="px-5 py-2.5 bg-transparent hover:bg-slate-100 border border-slate-300 text-slate-700 rounded-xl text-sm font-semibold transition-all cursor-pointer disabled:opacity-50"
          >
            Cancel
          </button>
          
          <button
            type="submit"
            form="device-form"
            disabled={submitting}
            className="px-5 py-2.5 bg-[#2563EB] hover:bg-blue-700 active:bg-blue-800 text-white rounded-xl text-sm font-semibold shadow-sm hover:shadow-md flex items-center gap-2 transition-all cursor-pointer disabled:opacity-50"
          >
            <Cpu className="w-4 h-4" />
            <span>{submitting ? 'Saving...' : isEdit ? 'Save Changes' : 'Create Device'}</span>
          </button>
        </div>

      </div>
    </div>
  );
};
