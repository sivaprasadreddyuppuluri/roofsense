"""The account manager's area: a password, then a work queue of enquiries.

Layout: the queue on the left (filter, search, list), the selected enquiry on
the right. Display only - access check and formatting live in roofsense.manager,
database access in roofsense.storage.
"""

import streamlit as st
from sqlalchemy import Engine

from roofsense.manager import (
    QueueView,
    area_by_direction,
    delete_question,
    energy_rows,
    escape_markdown,
    face_rows,
    filter_enquiries,
    google_maps_url,
    mailto_url,
    notes_preview,
    password_matches,
    place_label,
    quality_notes,
    queue_counts,
    received_day,
    received_label,
    roof_title,
)
from roofsense.storage import (
    EnquiryStatus,
    SavedSubmission,
    StorageError,
    delete_enquiry,
    list_submissions,
    load_submission,
    update_enquiry,
)

LIST_KEY = "enquiry_list"
MESSAGE_KEY = "manager_message"  # (level, text): "success" or "warning"
MESSAGE_ICONS = {"success": ":material/check:", "warning": ":material/info:"}
GONE = "This enquiry was deleted, perhaps in another tab."
LIST_ROW_HEIGHT_PX = 35
LIST_MAX_HEIGHT_PX = 640  # longer lists scroll; search narrows them down
STATUS_DOTS = {
    EnquiryStatus.NEW: "🔵",
    EnquiryStatus.CONTACTED: "🟡",
    EnquiryStatus.QUOTE_SENT: "🟣",
    EnquiryStatus.WON: "🟢",
    EnquiryStatus.LOST: "⚪",
}


def show_login(expected_password: str | None) -> None:
    """Password form. Sets st.session_state.manager_unlocked on success."""
    st.subheader("Account manager")
    if not expected_password:
        st.info(
            "The account manager area is locked. Set ACCOUNT_MANAGER_PASSWORD in .env "
            "and restart the app.",
            icon=":material/lock:",
        )
        return
    with st.form("manager_login", width=360):
        given = st.text_input("Password", type="password")
        if st.form_submit_button("Open enquiries", type="primary", width="stretch"):
            if password_matches(given, expected=expected_password):
                st.session_state.manager_unlocked = True
                st.rerun()
            st.error("That password is not correct.")


def show_enquiries(engine: Engine) -> None:
    try:
        enquiries = list_submissions(engine)
    except StorageError:
        st.error("The enquiries could not be loaded. Is the database reachable?")
        return
    # Result of the last action (status, notes, delete), shown once, inline:
    # announced to screen readers like any status text, unlike Streamlit's toasts.
    if message := st.session_state.pop(MESSAGE_KEY, None):
        level, text = message
        getattr(st, level)(text, icon=MESSAGE_ICONS[level])
    if not enquiries:
        st.info("No enquiries yet.", icon=":material/inbox:")
        return

    # The list's toolbar (download, search, fullscreen) only adds noise here.
    st.html(
        f"<style>.st-key-{LIST_KEY} [data-testid='stElementToolbar']"
        "{display:none}</style>"
    )
    counts = queue_counts(enquiries)
    queue_col, detail_col = st.columns([1, 1], gap="large")

    with queue_col:
        view = st.segmented_control(
            "Show",
            list(QueueView),
            default=QueueView.OPEN,
            format_func=lambda v: f"{v.value} {counts[v]}",
            required=True,
            label_visibility="collapsed",
            key="manager_view",
        )
        search = st.text_input(
            "Search",
            placeholder="Search name, email, street or postcode",
            icon=":material/search:",
            label_visibility="collapsed",
            key="manager_search",
        )
        shown = filter_enquiries(enquiries, view, search)
        if not shown:
            st.caption("No enquiries here.")
            return
        table = st.dataframe(
            [
                {
                    "Status": f"{STATUS_DOTS[e.status]} {e.status.value}",
                    "Name": e.name,
                    "Place": place_label(e.address),
                    "Roof": f"{e.total_area_m2:,.0f} m²",
                    "Received": received_day(e.created_at),
                }
                for e in shown
            ],
            column_config={
                "Status": st.column_config.TextColumn(width=115),
                "Name": st.column_config.TextColumn(width=130),
                "Place": st.column_config.TextColumn(width=165),
                "Roof": st.column_config.TextColumn(width=75),
                "Received": st.column_config.TextColumn(width=70),
            },
            hide_index=True,
            height=min(LIST_MAX_HEIGHT_PX, LIST_ROW_HEIGHT_PX * (len(shown) + 1) + 3),
            on_select="rerun",
            selection_mode="single-row",
            selection_default={"selection": {"rows": [0]}},
            key=LIST_KEY,
            alt="Enquiries, newest first",
        )
        rows = table.selection.rows
        selected = shown[rows[0]] if rows and rows[0] < len(shown) else shown[0]

    with detail_col:
        try:
            enquiry = load_submission(engine, selected.id)
        except LookupError:  # deleted since the list was loaded
            st.warning(GONE, icon=":material/info:")
            return
        _show_enquiry(engine, enquiry)


# --- One enquiry -------------------------------------------------------------------


def _save_status(engine: Engine, enquiry_id: int, key: str) -> None:
    status = st.session_state[key]
    try:
        update_enquiry(engine, enquiry_id, status=status)
    except LookupError:
        st.session_state[MESSAGE_KEY] = ("warning", GONE)
        return
    st.session_state[MESSAGE_KEY] = ("success", f"Status set to {status.value}.")


@st.dialog("Notes", width="medium")
def _notes_dialog(engine: Engine, enquiry: SavedSubmission) -> None:
    st.caption(
        f"Internal notes about {escape_markdown(enquiry.name)}. "
        "Homeowners never see them."
    )
    notes = st.text_area(
        "Notes",
        value=enquiry.notes,
        placeholder="Calls, agreements, next steps",
        height=260,
        label_visibility="collapsed",
        key=f"notes_{enquiry.id}",
    )
    if st.button("Save", type="primary", icon=":material/save:"):
        try:
            update_enquiry(engine, enquiry.id, notes=notes)
        except LookupError:
            st.session_state[MESSAGE_KEY] = ("warning", GONE)
        else:
            st.session_state[MESSAGE_KEY] = ("success", "Notes saved.")
        st.rerun()  # closes the dialog and shows the new preview


@st.dialog("Delete enquiry?")
def _delete_dialog(engine: Engine, enquiry: SavedSubmission) -> None:
    st.text(delete_question(enquiry))  # plain text: a name can't change formatting
    delete_col, cancel_col = st.columns(2)
    if delete_col.button("Delete", type="primary", width="stretch"):
        try:
            delete_enquiry(engine, enquiry.id)
        except LookupError:
            pass  # already deleted, e.g. in another tab: same outcome
        except StorageError:
            st.error("The enquiry could not be deleted. Please try again.")
            return
        st.session_state[MESSAGE_KEY] = (
            "success",
            f"Enquiry from {escape_markdown(enquiry.name)} deleted.",
        )
        # Forget the list selection (its row would now be someone else's enquiry)
        # and this enquiry's widget state (in case a database reuses its id).
        for key in (LIST_KEY, f"notes_{enquiry.id}", f"status_{enquiry.id}"):
            st.session_state.pop(key, None)
        st.rerun()
    if cancel_col.button("Cancel", width="stretch"):
        st.rerun()


def _show_enquiry(engine: Engine, enquiry: SavedSubmission) -> None:
    with st.container(border=True):
        name_col, status_col = st.columns([3, 2], vertical_alignment="center")
        name_col.subheader(escape_markdown(enquiry.name))
        status_key = f"status_{enquiry.id}"
        status_col.selectbox(
            "Status",
            list(EnquiryStatus),
            index=list(EnquiryStatus).index(enquiry.status),
            format_func=lambda s: f"{STATUS_DOTS[s]} {s.value}",
            label_visibility="collapsed",
            key=status_key,
            on_change=_save_status,
            args=(engine, enquiry.id, status_key),
        )
        st.markdown(
            f":material/location_on: {escape_markdown(enquiry.address)}  \n"
            f":material/mail: {escape_markdown(enquiry.email)}  \n"
            f":gray[:material/schedule: Received {received_label(enquiry.created_at)}]"
        )
        with st.container(horizontal=True):
            st.link_button(
                "Email",
                mailto_url(enquiry.email),
                icon=":material/mail:",
                type="primary",
            )
            st.link_button(
                "Google Maps",
                google_maps_url(enquiry.latitude, enquiry.longitude),
                icon=":material/map:",
            )
            if not enquiry.notes.strip() and st.button(
                "Notes", icon=":material/edit_note:", key=f"add_notes_{enquiry.id}"
            ):
                _notes_dialog(engine, enquiry)
            if st.button(
                "Delete enquiry",
                icon=":material/delete:",
                type="tertiary",
                key=f"delete_enquiry_{enquiry.id}",
            ):
                _delete_dialog(engine, enquiry)

        areas = dict(area_by_direction(enquiry.roofs))
        energy = enquiry.energy
        with st.container(horizontal=True):
            st.metric("Roof area", f"{sum(areas.values()):,.0f} m²", border=True)
            st.metric("Facing south", f"{areas.get('South', 0):,.0f} m²", border=True)
            st.metric(
                "Electricity",
                f"{energy.annual_kwh:,.0f} kWh" if energy.annual_kwh else "–",
                border=True,
            )

        notes = quality_notes(enquiry)
        if notes:
            with st.container(horizontal=True, gap="small"):
                for note in notes:
                    st.badge(note, icon=":material/info:", color="orange")

        preview, more = notes_preview(enquiry.notes)
        if preview:
            with st.container(border=True, gap="xsmall"):
                st.markdown(":material/sticky_note_2: **Notes**")
                st.markdown("  \n".join(preview))
                if st.button(
                    "More" if more else "Edit",
                    icon=":material/expand_more:" if more else ":material/edit:",
                    type="tertiary",
                    key=f"open_notes_{enquiry.id}",
                ):
                    _notes_dialog(engine, enquiry)

    roofs_tab, energy_tab = st.tabs(["Roofs", "Energy use"])
    with roofs_tab:
        st.caption(
            "Area by direction: "
            + " · ".join(f"{group} {area:,.0f} m²" for group, area in areas.items())
        )
        for roof in enquiry.roofs:
            st.markdown(f"**{roof_title(roof)}**")
            st.table(face_rows(roof), border="horizontal", hide_index=True)
    with energy_tab:
        st.table(dict(energy_rows(energy)), border="horizontal")
        st.caption(
            f"Consent given on {received_label(enquiry.created_at)}: "
            f"“{enquiry.consent_text}”"
        )
