"""Beta setup: credentials used only for initial login."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from . import DOMAIN, cache_path
from .core import Client, SomfyError, LEVELS, session, save_json

class SomfyFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            http = session()
            try:
                client = Client(http, None)
                sites = await client.sites(user_input)
                self.sites = {s["site_id"]: str(s.get("label") or s.get("name") or s["site_id"]) for s in sites if isinstance(s.get("site_id"), str) and s["site_id"] and s.get("security_level") in LEVELS}
                self.token = client.token
                if not self.sites:
                    errors["base"] = "no_sites"
                elif len(self.sites) == 1:
                    return await self.finish(next(iter(self.sites)))
                else:
                    return await self.async_step_site()
            except (SomfyError, OSError, ValueError, KeyError):
                errors["base"] = "cannot_connect"
            finally:
                await http.close()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("username"): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL)),
            vol.Required("password"): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
        }), errors=errors)

    async def async_step_site(self, user_input=None):
        if user_input is not None and user_input["site_id"] in self.sites:
            return await self.finish(user_input["site_id"])
        return self.async_show_form(step_id="site", data_schema=vol.Schema({
            vol.Required("site_id"): vol.In(self.sites)
        }))

    async def finish(self, site_id):
        await self.async_set_unique_id(site_id)
        self._abort_if_unique_id_configured()
        await self.hass.async_add_executor_job(save_json, cache_path(self.hass, site_id), self.token)
        self.token = None
        return self.async_create_entry(title="Somfy Protect Direct Beta", data={"site_id": site_id})

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            http = session()
            try:
                client = Client(http, None)
                sites = await client.sites(user_input)
                if not any(s.get("site_id") == entry.data["site_id"] for s in sites):
                    errors["base"] = "wrong_site"
                else:
                    await self.hass.async_add_executor_job(
                        save_json, cache_path(self.hass, entry.data["site_id"]), client.token
                    )
                    return self.async_update_reload_and_abort(entry)
            except (SomfyError, OSError, ValueError, KeyError):
                errors["base"] = "cannot_connect"
            finally:
                await http.close()
        return self.async_show_form(step_id="reconfigure", data_schema=vol.Schema({
            vol.Required("username"): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL)),
            vol.Required("password"): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
        }), errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry):
        return SomfyOptions()

class SomfyOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id="init", menu_options=["credentials", "commands"])

    async def async_step_credentials(self, user_input=None):
        errors = {}
        if user_input is not None:
            http = session()
            try:
                client = Client(http, None)
                sites = await client.sites(user_input)
                if not any(s.get("site_id") == self.config_entry.data["site_id"] for s in sites):
                    errors["base"] = "wrong_site"
                else:
                    await self.hass.async_add_executor_job(save_json, cache_path(self.hass, self.config_entry.data["site_id"]), client.token)
                    self.hass.async_create_task(self.hass.config_entries.async_reload(self.config_entry.entry_id))
                    return self.async_create_entry(title="", data=dict(self.config_entry.options))
            except (SomfyError, OSError, ValueError, KeyError):
                errors["base"] = "cannot_connect"
            finally:
                await http.close()
        return self.async_show_form(step_id="credentials", data_schema=vol.Schema({
            vol.Required("username"): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL)),
            vol.Required("password"): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
        }), errors=errors)

    async def async_step_commands(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="commands", data_schema=vol.Schema({
            vol.Required("allow_control", default=self.config_entry.options.get("allow_control", False)): bool
        }))