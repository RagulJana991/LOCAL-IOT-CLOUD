import React, { useEffect, useState } from 'react';
import { Outlet } from 'react-router';
import { Box, useMediaQuery } from '@mui/material';
import { Sidebar } from './Sidebar';
import { Header } from './Header';
import { AIEngineFloatingButton } from '../components/AIEngineFloatingButton';

export const AppLayout: React.FC = () => {
  const isTablet = useMediaQuery('(min-width:768px) and (max-width:1023px)');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(isTablet);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    setSidebarCollapsed(isTablet);
  }, [isTablet]);

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh', width: '100vw', overflow: 'hidden' }}>
      {/* Responsive Navigation Drawer */}
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileOpen}
        onMobileClose={() => setMobileOpen(false)}
      />

      {/* Main Viewport Container */}
      <Box
        sx={{
          display: 'flex',
          flexDirection: 'column',
          flexGrow: 1,
          height: '100vh',
          minWidth: 0,
          overflow: 'hidden',
        }}
      >
        {/* Top Header */}
        <Header onOpenMobileMenu={() => setMobileOpen(true)} />

        {/* Dynamic Scrollable Content */}
        <Box
          component="main"
          sx={{
            flexGrow: 1,
            p: { xs: 2, sm: 3 },
            overflowY: 'auto',
            bgcolor: 'background.default',
            transition: 'background-color 0.2s ease',
          }}
        >
          <Outlet />
        </Box>
      </Box>

      {/* Floating AI Engine Button */}
      <AIEngineFloatingButton />
    </Box>
  );
};
