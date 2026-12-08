import "react-native-get-random-values";
import { Buffer } from "buffer";
import process from "process";

if (typeof globalThis.Buffer === "undefined") {
  (globalThis as unknown as { Buffer: typeof Buffer }).Buffer = Buffer;
}
if (typeof globalThis.process === "undefined") {
  (globalThis as unknown as { process: typeof process }).process = process;
}
