import { useQuery } from '@tanstack/react-query';
import { getPlatformCapabilities } from '../api/capabilities';

const REFRESH_INTERVAL = 30000;

export const usePlatformCapabilities = (enabled = true) => {
  return useQuery({
    queryKey: ['platform', 'capabilities'],
    queryFn: getPlatformCapabilities,
    refetchInterval: REFRESH_INTERVAL,
    enabled,
  });
};
