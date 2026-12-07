/** The deployed demo (NEXT_PUBLIC_READ_ONLY=1) never changes the recordings: actions stay in the browser and a refresh resets them. */
export const READ_ONLY = process.env.NEXT_PUBLIC_READ_ONLY === "1";
