/** POST /account reply. The server takes the account from the token, never from account_id. */
export type AccountSession = {
  account_id: string;
  token: string;
  is_demo: false;
  warning: string;
};
