const { getDefaultConfig } = require("expo/metro-config");

// Expo detects the pnpm workspace and watches the shared @inhouse/* packages (TypeScript source).
module.exports = getDefaultConfig(__dirname);
