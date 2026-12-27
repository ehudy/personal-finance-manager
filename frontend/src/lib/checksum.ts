/** The SHA-256 checksum of a file, as programs usually write it. Calculated here, so nothing is sent anywhere. */
export async function checksumOf(content: Blob): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", await content.arrayBuffer()));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
}
