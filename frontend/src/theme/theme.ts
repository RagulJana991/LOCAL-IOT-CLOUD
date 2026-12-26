import { createTheme } from '@mui/material/styles';
import type { Theme } from '@mui/material/styles';
import type { ThemeType } from '../store/themeStore';

export const getAppTheme = (mode: ThemeType): Theme => {
  const isDark = mode === 'dark';

  const primaryMain = isDark ? '#3B82F6' : '#2563EB';
  const primaryHover = isDark ? '#2563EB' : '#1D4ED8';
  const bgDefault = isDark ? '#0B1120' : '#F5F7FB';
  const bgPaper = isDark ? '#111827' : '#FFFFFF';
  const borderColor = isDark ? '#1F2937' : '#E4E7EC';
  const textPrimary = isDark ? '#F8FAFC' : '#101828';
  const textSecondary = isDark ? '#94A3B8' : '#667085';
  const cardShadow = isDark
    ? '0 1px 3px rgba(0, 0, 0, 0.35)'
    : '0 1px 2px rgba(16, 24, 40, 0.04), 0 1px 3px rgba(16, 24, 40, 0.06)';

  return createTheme({
    palette: {
      mode: isDark ? 'dark' : 'light',
      primary: {
        main: primaryMain,
        dark: primaryHover,
      },
      secondary: {
        main: '#06B6D4',
      },
      success: {
        main: '#16A34A',
      },
      warning: {
        main: '#D97706',
      },
      error: {
        main: '#DC2626',
      },
      divider: borderColor,
      background: {
        default: bgDefault,
        paper: bgPaper,
      },
      text: {
        primary: textPrimary,
        secondary: textSecondary,
      },
    },
    shape: {
      borderRadius: 8,
    },
    typography: {
      fontFamily: '"Inter", system-ui, -apple-system, sans-serif',
      fontSize: 14,
      htmlFontSize: 16,
      h1: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 700, fontSize: '28px', lineHeight: 1.25 },
      h2: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 700, fontSize: '26px', lineHeight: 1.25 },
      h3: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 700, fontSize: '24px', lineHeight: 1.3 },
      h4: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 700, fontSize: '26px', lineHeight: 1.3 },
      h5: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 600, fontSize: '18px', lineHeight: 1.35 },
      h6: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 600, fontSize: '16px', lineHeight: 1.4 },
      subtitle1: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 600, fontSize: '14px', lineHeight: 1.45 },
      subtitle2: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 600, fontSize: '14px', lineHeight: 1.45 },
      body1: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 400, fontSize: '14px', lineHeight: 1.5 },
      body2: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 400, fontSize: '13px', lineHeight: 1.5 },
      caption: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 400, fontSize: '12px', lineHeight: 1.4 },
      button: { fontFamily: '"Inter", system-ui, sans-serif', fontWeight: 500, fontSize: '14px' },
    },
    components: {
      MuiPaper: {
        styleOverrides: {
          root: {
            backgroundColor: bgPaper,
            backgroundImage: 'none',
            boxShadow: cardShadow,
            borderRadius: '12px',
            border: `1px solid ${borderColor}`,
          },
        },
      },
      MuiCard: {
        styleOverrides: {
          root: {
            backgroundColor: bgPaper,
            backgroundImage: 'none',
            boxShadow: cardShadow,
            borderRadius: '12px',
            border: `1px solid ${borderColor}`,
          },
        },
      },
      MuiDialog: {
        styleOverrides: {
          paper: {
            borderRadius: '14px',
            backgroundColor: bgPaper,
            border: `1px solid ${borderColor}`,
            boxShadow: '0 20px 40px rgba(16, 24, 40, 0.16)',
          },
        },
      },
      MuiButton: {
        styleOverrides: {
          root: {
            borderRadius: '8px',
            textTransform: 'none',
            fontWeight: 500,
            boxShadow: 'none',
            transition: 'background-color 0.15s ease, border-color 0.15s ease',
            '&:hover': {
              boxShadow: 'none',
            },
          },
          contained: {
            boxShadow: 'none',
            '&:hover': {
              boxShadow: 'none',
            },
          },
          outlined: {
            borderColor,
            '&:hover': {
              borderColor: primaryMain,
              backgroundColor: isDark ? 'rgba(59, 130, 246, 0.08)' : 'rgba(37, 99, 235, 0.04)',
            },
          },
        },
      },
      MuiOutlinedInput: {
        styleOverrides: {
          root: {
            borderRadius: '8px',
            backgroundColor: bgPaper,
            '& .MuiOutlinedInput-notchedOutline': {
              borderColor,
            },
            '&:hover .MuiOutlinedInput-notchedOutline': {
              borderColor: textSecondary,
            },
            '&.Mui-focused .MuiOutlinedInput-notchedOutline': {
              borderColor: primaryMain,
              borderWidth: '1.5px',
            },
          },
        },
      },
      MuiAppBar: {
        styleOverrides: {
          root: {
            backgroundColor: bgPaper,
            backgroundImage: 'none',
            boxShadow: 'none',
            borderBottom: `1px solid ${borderColor}`,
            borderRadius: 0,
            borderTop: 'none',
            borderLeft: 'none',
            borderRight: 'none',
          },
        },
      },
      MuiTableHead: {
        styleOverrides: {
          root: {
            backgroundColor: isDark ? '#1E293B' : '#F8FAFC',
          },
        },
      },
      MuiTableCell: {
        styleOverrides: {
          root: {
            borderBottom: `1px solid ${borderColor}`,
          },
          head: {
            color: textSecondary,
            fontWeight: 600,
            fontSize: '12px',
            textTransform: 'uppercase',
            letterSpacing: '0.04em',
          },
        },
      },
    },
  });
};
