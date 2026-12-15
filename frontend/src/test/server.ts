import { setupServer } from "msw/node";

/** The MSW server every test shares. Add handlers per test with server.use(). */
export const server = setupServer();
