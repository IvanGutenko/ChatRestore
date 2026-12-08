module.exports = {
  preset: "ts-jest",
  testEnvironment: "node",
  testMatch: ["**/__tests__/**/*.test.ts"],
  moduleNameMapper: {
    "^expo-file-system$": "<rootDir>/src/stubs/empty.js",
    "^expo-sharing$": "<rootDir>/src/stubs/empty.js",
  },
};
