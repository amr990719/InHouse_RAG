/**
 * Backend origin. Simulator: http://localhost:8000. Android emulator: http://10.0.2.2:8000.
 * Physical device: your computer's LAN address. Set EXPO_PUBLIC_API_URL to override.
 */
export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000";
