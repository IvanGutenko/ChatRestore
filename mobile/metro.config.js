const path = require("path");
const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);
const emptyStub = path.resolve(__dirname, "src/stubs/empty.js");

config.resolver.extraNodeModules = {
  ...config.resolver.extraNodeModules,
  buffer: require.resolve("buffer/"),
  crypto: require.resolve("crypto-browserify"),
  events: require.resolve("events/"),
  stream: require.resolve("stream-browserify"),
  zlib: require.resolve("browserify-zlib"),
  path: require.resolve("path-browserify"),
  os: require.resolve("os-browserify/browser"),
  process: require.resolve("process/browser"),
  util: require.resolve("util/"),
  fs: emptyStub,
  net: emptyStub,
  tls: emptyStub,
  http: emptyStub,
  https: emptyStub,
  dgram: emptyStub,
  child_process: emptyStub,
  dns: emptyStub,
  constants: emptyStub,
  readline: emptyStub,
  vm: emptyStub,
  worker_threads: emptyStub,
  module: emptyStub,
  assert: require.resolve("util/"),
};

module.exports = config;
