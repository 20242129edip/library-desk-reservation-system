import tkinter as tk
from tkinter import ttk, messagebox
import json
import os
import hashlib
from datetime import datetime, timedelta


def time_to_min(time_str: str) -> int:
    parts = time_str.split(":")
    return int(parts[0]) * 60 + int(parts[1])


def min_to_time(minutes: int) -> str:
    if minutes >= 1440:
        return "00:00"
    h = minutes // 60
    m = minutes % 60
    return f"{h:02d}:{m:02d}"


def format_minutes_label(minutes: int) -> str:
    if minutes < 60 and minutes % 30 != 0:
        return f"{minutes} Min"
    if minutes == 30:
        return "30 Min"
    hrs = minutes / 60
    if minutes % 30 == 0:
        return f"{hrs:g} Hr" if hrs == 1 else f"{hrs:g} Hrs"
    return f"{minutes} Min"


def hash_password(raw_pw: str) -> str:
    return hashlib.sha256(raw_pw.encode("utf-8")).hexdigest()


def is_sha256_hex(val: str) -> bool:
    if not isinstance(val, str) or len(val) != 64:
        return False
    return all(c in "0123456789abcdef" for c in val.lower())


class User:
    def __init__(self, user_id: str, name: str, password: str, role: str):
        self.user_id = user_id
        self.name = name
        self.password = password
        self.role = role

    def to_dict(self):
        return {
            "user_id": self.user_id,
            "name": self.name,
            "password": self.password,
            "role": self.role
        }


class Student(User):
    def __init__(self, student_id: str, name: str, password: str):
        super().__init__(student_id, name, password, "student")


class Librarian(User):
    def __init__(self, staff_id: str, name: str, password: str):
        super().__init__(staff_id, name, password, "librarian")


class Desk:
    def __init__(self, desk_id: str, zone: str, feature: str):
        self.desk_id = desk_id
        self.zone = zone
        self.feature = feature


class Reservation:
    def __init__(
        self,
        res_id: str,
        student_id: str,
        student_name: str,
        desk: Desk,
        booking_date: str,
        start_min: int,
        end_min: int,
        official_start_min: int = None,
        quota_min: int = None,
        status: str = "Waiting Check-In",
        is_active: bool = True,
        source: str = "Student App",
        created_at: str = None
    ):
        self.res_id = res_id
        self.student_id = student_id
        self.student_name = student_name
        self.desk = desk
        self.booking_date = booking_date
        self.start_min = start_min
        self.end_min = end_min
        self.official_start_min = official_start_min if official_start_min is not None else start_min
        self.quota_min = quota_min if quota_min is not None else max(0, end_min - self.official_start_min)
        self.status = status
        self.is_active = is_active
        self.source = source
        self.created_at = created_at or datetime.now().strftime("%Y-%m-%d %H:%M")

    def time_range_str(self) -> str:
        return f"{min_to_time(self.start_min)} - {min_to_time(self.end_min)}"

    def bonus_min(self) -> int:
        return max(0, min(self.end_min, self.official_start_min) - self.start_min)

    def duration_str(self) -> str:
        base = format_minutes_label(self.quota_min)
        b_min = self.bonus_min()
        if b_min > 0 and self.quota_min > 0:
            return f"{base} (+{b_min}m)"
        return base

    def to_dict(self):
        return {
            "res_id": self.res_id,
            "student_id": self.student_id,
            "student_name": self.student_name,
            "desk_id": self.desk.desk_id,
            "booking_date": self.booking_date,
            "start_min": self.start_min,
            "end_min": self.end_min,
            "official_start_min": self.official_start_min,
            "quota_min": self.quota_min,
            "status": self.status,
            "is_active": self.is_active,
            "source": self.source,
            "created_at": self.created_at
        }


class LibrarySystem:
    def __init__(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.users_file = os.path.join(base_dir, "users.json")
        self.data_file = os.path.join(base_dir, "reservations.json")
        self.report_file = os.path.join(base_dir, "library_report.txt")

        self.opening_min = 8 * 60
        self.closing_min = 24 * 60
        self.max_single_min = 180
        self.max_daily_min = 240
        self.noshow_grace_min = 15

        self.start_times = [min_to_time(m) for m in range(self.opening_min, self.closing_min, 30)]
        self.durations = {
            "30 Min": 30,
            "1 Hour": 60,
            "1.5 Hours": 90,
            "2 Hours": 120,
            "2.5 Hours": 150,
            "3 Hours": 180
        }
        self.zones = ["All Zones", "Silent Zone", "General Zone", "PC & Group Zone"]

        self.users = []
        self.desks = self._create_initial_desks()
        self.reservations = []
        self.next_id = 101

        self.load_users()
        self.load_data()
        self.auto_update_statuses()

    def _create_initial_desks(self):
        desks = []
        for i in range(1, 5):
            desks.append(Desk(f"D0{i}", "Silent Zone", "Power Outlet"))
        for i in range(5, 9):
            desks.append(Desk(f"D0{i}", "General Zone", "Power Outlet"))
        for i in range(9, 13):
            code = f"D0{i}" if i < 10 else f"D{i}"
            desks.append(Desk(code, "PC & Group Zone", "PC + Power Outlet"))
        return desks

    def get_today_str(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def get_now_minutes(self) -> int:
        now = datetime.now()
        return now.hour * 60 + now.minute

    def get_bookable_dates(self):
        today = datetime.now().date()
        date_options = []
        for offset in range(8):
            d = today + timedelta(days=offset)
            iso = d.strftime("%Y-%m-%d")
            day_name = d.strftime("%a")
            if offset == 0:
                label = f"{iso} ({day_name} - Today)"
            elif offset == 1:
                label = f"{iso} ({day_name} - Tomorrow)"
            else:
                label = f"{iso} ({day_name})"
            date_options.append((label, iso))
        return date_options

    def is_date_within_allowed_week(self, booking_date: str) -> bool:
        try:
            target = datetime.strptime(booking_date, "%Y-%m-%d").date()
        except ValueError:
            return False
        today = datetime.now().date()
        max_date = today + timedelta(days=7)
        return today <= target <= max_date

    def get_start_options_for_date(self, booking_date: str):
        if booking_date != self.get_today_str():
            return list(self.start_times)

        now_min = self.get_now_minutes()
        if now_min < self.opening_min:
            return list(self.start_times)
        if now_min >= self.closing_min:
            return []

        future_slots = [t for t in self.start_times if time_to_min(t) > now_min]
        return ["Now"] + future_slots

    def get_allowed_durations_for_choice(self, start_choice: str):
        if start_choice == "Now":
            now_min = max(self.opening_min, self.get_now_minutes())
            if now_min % 30 == 0:
                official_start = now_min
            else:
                official_start = ((now_min // 30) + 1) * 30

            if official_start >= self.closing_min:
                rem = max(1, self.closing_min - now_min)
                return {f"Until 00:00 ({rem}m)": rem}

            remaining = self.closing_min - official_start
            limit = min(self.max_single_min, remaining)
            return {label: mins for label, mins in self.durations.items() if mins <= limit}

        start_min = time_to_min(start_choice)
        remaining = self.closing_min - start_min
        limit = min(self.max_single_min, remaining)
        return {label: mins for label, mins in self.durations.items() if mins <= limit}

    def resolve_window(self, start_choice: str, duration_min: int):
        if start_choice == "Now":
            now_min = max(self.opening_min, self.get_now_minutes())
            if now_min % 30 == 0:
                official_start = now_min
            else:
                official_start = ((now_min // 30) + 1) * 30

            if official_start >= self.closing_min:
                end_min = self.closing_min
                quota_min = max(0, end_min - now_min)
                return now_min, now_min, end_min, quota_min, 0

            end_min = min(self.closing_min, official_start + duration_min)
            quota_min = max(0, end_min - official_start)
            bonus_min = max(0, official_start - now_min)
            return now_min, official_start, end_min, quota_min, bonus_min

        actual_start = time_to_min(start_choice)
        end_min = actual_start + duration_min
        return actual_start, actual_start, end_min, duration_min, 0

    def load_users(self):
        self.users = []
        migrated = False
        if os.path.exists(self.users_file):
            try:
                with open(self.users_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        try:
                            uid = str(item["user_id"]).strip()
                            uname = str(item["name"]).strip()
                            raw_pw = str(item["password"])
                            role = str(item.get("role", "student"))
                            if not uid or not uname or not raw_pw:
                                continue
                            if not is_sha256_hex(raw_pw):
                                raw_pw = hash_password(raw_pw)
                                migrated = True
                            if role == "librarian":
                                self.users.append(Librarian(uid, uname, raw_pw))
                            else:
                                self.users.append(Student(uid, uname, raw_pw))
                        except Exception:
                            continue
            except Exception:
                self.users = []

        if not any(u.role == "librarian" and u.user_id.lower() == "admin" for u in self.users):
            self.users.insert(0, Librarian("admin", "Library Admin", hash_password("1234")))
            migrated = True

        if migrated:
            self.save_users()

    def save_users(self):
        data = [u.to_dict() for u in self.users]
        with open(self.users_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)

    def register_student(self, student_id: str, name: str, password: str):
        if not student_id or not name or not password:
            return False, "Please fill in Student ID, Full Name, and Password."

        if student_id.lower() == "admin":
            return False, "This ID is reserved for system administration."

        for u in self.users:
            if u.user_id.lower() == student_id.lower():
                return False, f"Account with ID '{student_id}' already exists. Please log in."

        new_student = Student(student_id, name, hash_password(password))
        self.users.append(new_student)
        self.save_users()
        return True, f"Student account created for {name}. You can now sign in!"

    def authenticate(self, user_id: str, password: str):
        hashed_input = hash_password(password)
        for u in self.users:
            if u.user_id.lower() == user_id.lower() and u.password == hashed_input:
                return u
        return None

    def auto_update_statuses(self) -> bool:
        today_str = self.get_today_str()
        now_min = self.get_now_minutes()
        changed = False

        for r in self.reservations:
            if not r.is_active:
                continue

            if r.booking_date < today_str:
                r.is_active = False
                if r.status == "Waiting Check-In":
                    r.quota_min = 0
                    r.status = "Released (15m No-Show)"
                else:
                    r.status = "Completed"
                changed = True
            elif r.booking_date == today_str:
                if now_min >= r.end_min:
                    r.is_active = False
                    if r.status == "Waiting Check-In":
                        r.quota_min = 0
                        r.status = "Released (15m No-Show)"
                    else:
                        r.status = "Completed"
                    changed = True
                elif r.status == "Waiting Check-In" and now_min >= r.start_min + self.noshow_grace_min:
                    r.is_active = False
                    r.quota_min = 0
                    r.status = "Released (15m No-Show)"
                    changed = True

        if changed:
            self.save_data()
        return changed

    def get_desk_by_id(self, desk_id: str):
        for desk in self.desks:
            if desk.desk_id == desk_id:
                return desk
        return None

    def get_reservation_by_id(self, res_id: str):
        for res in self.reservations:
            if res.res_id == res_id:
                return res
        return None

    def get_overlapping_reservation(self, desk_id: str, booking_date: str, start_min: int, end_min: int):
        matches = [
            r for r in self.reservations
            if r.is_active
            and r.booking_date == booking_date
            and r.desk.desk_id == desk_id
            and start_min < r.end_min
            and r.start_min < end_min
        ]
        if not matches:
            return None
        matches.sort(key=lambda x: x.start_min)
        return matches[0]

    def student_has_overlap(self, student_id: str, booking_date: str, start_min: int, end_min: int):
        for r in self.reservations:
            if r.is_active and r.booking_date == booking_date and r.student_id.lower() == student_id.lower():
                if start_min < r.end_min and r.start_min < end_min:
                    return r
        return None

    def get_student_daily_used_minutes(self, student_id: str, booking_date: str) -> int:
        total = 0
        for r in self.reservations:
            if r.booking_date == booking_date and r.student_id.lower() == student_id.lower():
                if r.is_active or r.status in ("Completed", "Completed (Early Out)"):
                    total += r.quota_min
        return total

    def validate_student_slot(
        self,
        student_id: str,
        student_name: str,
        booking_date: str,
        start_choice: str,
        duration_min: int
    ):
        self.auto_update_statuses()

        if not student_id or not student_name:
            return False, "Please enter both Student ID and Student Full Name."

        if student_id.lower() == "admin":
            return False, "Admin ID cannot be used as a student ID."

        if not self.is_date_within_allowed_week(booking_date):
            return False, "Reservations can only be made from today up to 7 days ahead."

        today_str = self.get_today_str()
        now_min = self.get_now_minutes()

        if start_choice == "Now":
            if booking_date != today_str:
                return False, "'Now' option is only valid for today's date."
            if now_min < self.opening_min or now_min >= self.closing_min:
                return False, "Library is currently closed (Operating hours: 08:00 - 00:00)."

        actual_start, official_start, end_min, quota_min, _ = self.resolve_window(start_choice, duration_min)

        if actual_start < self.opening_min or actual_start >= self.closing_min:
            return False, "Library operating hours are between 08:00 and 00:00."

        if start_choice != "Now" and booking_date == today_str and actual_start < now_min:
            return (
                False,
                f"Start time {min_to_time(actual_start)} has already passed today "
                f"(Current time: {min_to_time(now_min)}).\n"
                f"Select 'Now' for immediate entry or pick an upcoming half-hour slot."
            )

        if quota_min > self.max_single_min or end_min > self.closing_min:
            return False, "Selected duration exceeds the 3-hour limit or 00:00 closing time."

        student_conflict = self.student_has_overlap(student_id, booking_date, actual_start, end_min)
        if student_conflict is not None:
            return (
                False,
                f"Student {student_id} already has an overlapping booking on {booking_date} "
                f"at Desk {student_conflict.desk.desk_id} ({student_conflict.time_range_str()})!"
            )

        used_today = self.get_student_daily_used_minutes(student_id, booking_date)
        if used_today + quota_min > self.max_daily_min:
            rem_min = max(0, self.max_daily_min - used_today)
            rem_text = "0 Min" if rem_min == 0 else format_minutes_label(rem_min)
            return (
                False,
                f"Daily 4-hour limit exceeded for {booking_date}!\n"
                f"Already booked: {format_minutes_label(used_today)} | Remaining quota: {rem_text}."
            )

        return True, "Valid"

    def book_desk(
        self,
        student_id: str,
        student_name: str,
        desk_id: str,
        booking_date: str,
        start_choice: str,
        duration_min: int,
        source: str = "Student App"
    ):
        valid, msg = self.validate_student_slot(student_id, student_name, booking_date, start_choice, duration_min)
        if not valid:
            return False, msg

        actual_start, official_start, end_min, quota_min, bonus_min = self.resolve_window(start_choice, duration_min)

        conflict = self.get_overlapping_reservation(desk_id, booking_date, actual_start, end_min)
        if conflict is not None:
            return (
                False,
                f"Desk {desk_id} is occupied during {conflict.time_range_str()} on {booking_date}."
            )

        desk = self.get_desk_by_id(desk_id)
        today_str = self.get_today_str()
        now_min = self.get_now_minutes()

        is_immediate = (
            booking_date == today_str
            and (start_choice == "Now" or (actual_start <= now_min < end_min))
        )
        is_librarian_immediate = source.startswith("Librarian") and is_immediate

        if source.startswith("Librarian"):
            actual_source = "Librarian (Walk-In)" if is_librarian_immediate else "Librarian (Advance)"
        else:
            actual_source = "Student App"

        initial_status = "Checked-In" if is_librarian_immediate else "Waiting Check-In"

        res_id = f"RES-{self.next_id}"
        self.next_id += 1

        new_res = Reservation(
            res_id,
            student_id,
            student_name,
            desk,
            booking_date,
            actual_start,
            end_min,
            official_start_min=official_start,
            quota_min=quota_min,
            status=initial_status,
            is_active=True,
            source=actual_source
        )
        self.reservations.append(new_res)
        self.save_data()

        bonus_note = (
            f"\nEarly Entry Bonus: +{bonus_min} min free until {min_to_time(official_start)} "
            f"(Quota used: {format_minutes_label(quota_min)})."
            if bonus_min > 0 else ""
        )

        if is_librarian_immediate:
            return (
                True,
                f"Immediate Walk-In Seat Assigned!\n"
                f"Date: {booking_date} | Time: {new_res.time_range_str()}{bonus_note}\n"
                f"Desk {desk_id} ({desk.zone}) assigned to {student_name} and marked OCCUPIED."
            )

        if is_immediate:
            return (
                True,
                f"Immediate Reservation Confirmed!\n"
                f"Date: {booking_date} | Time: {new_res.time_range_str()}{bonus_note}\n"
                f"Desk: {desk_id} ({desk.zone} - {desk.feature})\n"
                f"Please Check-In within 15 minutes or the desk will be auto-released."
            )

        open_checkin = min_to_time(max(self.opening_min, actual_start - 15))
        return (
            True,
            f"Advance Reservation Confirmed!\n"
            f"Date: {booking_date} | Time: {new_res.time_range_str()}\n"
            f"Desk: {desk_id} ({desk.zone} - {desk.feature})\n"
            f"Check-In opens on {booking_date} at {open_checkin} (auto-releases 15m after start)."
        )

    def check_in_reservation(self, res_id: str):
        self.auto_update_statuses()
        res = self.get_reservation_by_id(res_id)
        if res is None or not res.is_active:
            return False, "Reservation is no longer active (may have expired due to 15-min no-show)."

        today_str = self.get_today_str()
        earliest_checkin = max(self.opening_min, res.start_min - 15)

        if res.booking_date != today_str:
            return (
                False,
                f"Check-In is only available on the reservation date:\n"
                f"{res.booking_date} starting at {min_to_time(earliest_checkin)} (15 min before start)."
            )

        now_min = self.get_now_minutes()
        if now_min < earliest_checkin:
            return (
                False,
                f"Too early for Check-In!\n"
                f"Reserved Time: {res.time_range_str()} (Current Time: {min_to_time(now_min)})\n"
                f"Check-In opens 15 minutes before start time at {min_to_time(earliest_checkin)}."
            )

        if now_min >= res.end_min:
            return False, "This reservation time window has already ended."

        res.status = "Checked-In"
        self.save_data()
        return True, f"{res.student_name} checked in at Desk {res.desk.desk_id} ({res.time_range_str()})."

    def cancel_before_checkin(self, res_id: str):
        res = self.get_reservation_by_id(res_id)
        if res is None or not res.is_active:
            return False, "Active reservation not found."

        res.quota_min = 0
        res.is_active = False
        res.status = "Cancelled"
        self.save_data()
        return (
            True,
            f"Reservation {res.res_id} ({res.booking_date}, {res.time_range_str()}) has been cancelled.\n"
            f"Desk {res.desk.desk_id} is now FREE."
        )

    def early_check_out(self, res_id: str, leave_min: int):
        res = self.get_reservation_by_id(res_id)
        if res is None or not res.is_active:
            return False, "Active reservation not found."

        if res.start_min < leave_min < res.end_min:
            old_end = min_to_time(res.end_min)
            res.end_min = leave_min
            res.quota_min = max(0, leave_min - res.official_start_min)
            res.is_active = False
            res.status = "Completed (Early Out)"
            self.save_data()
            return (
                True,
                f"Early check-out recorded at {min_to_time(leave_min)}.\n"
                f"Desk {res.desk.desk_id} is now FREE from {min_to_time(leave_min)} to {old_end}!"
            )

        res.quota_min = 0
        res.is_active = False
        res.status = "Checked-Out (Early)"
        self.save_data()
        return True, f"Early check-out completed. Desk {res.desk.desk_id} is now completely FREE!"

    def release_unattended_desk(self, res_id: str):
        res = self.get_reservation_by_id(res_id)
        if res is None or not res.is_active:
            return False, "Active reservation not found."

        res.quota_min = 0
        res.is_active = False
        res.status = "Released (No-Show/Idle)"
        self.save_data()
        return True, f"Desk {res.desk.desk_id} released by Librarian and is now FREE."

    def get_stats(self, booking_date: str, start_min: int, end_min: int):
        total = len(self.desks)
        check_end = min(end_min, self.closing_min)
        if check_end <= start_min:
            check_end = min(start_min + 30, self.closing_min)
        booked = sum(
            1 for d in self.desks
            if self.get_overlapping_reservation(d.desk_id, booking_date, start_min, check_end) is not None
        )
        available = total - booked
        rate = int((booked / total) * 100) if total > 0 else 0
        return total, available, booked, rate

    def save_data(self):
        data = [r.to_dict() for r in self.reservations]
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)

    def load_data(self):
        self.reservations = []
        if not os.path.exists(self.data_file):
            return
        try:
            with open(self.data_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return

        if not isinstance(data, list):
            return

        max_num = 100
        today_str = self.get_today_str()
        now_min = self.get_now_minutes()
        changed = False

        for item in data:
            try:
                if "start_min" not in item or "end_min" not in item:
                    continue
                desk = self.get_desk_by_id(str(item["desk_id"]))
                if not desk:
                    continue

                s_min = max(self.opening_min, int(item["start_min"]))
                e_min = min(self.closing_min, int(item["end_min"]))
                if e_min <= s_min:
                    continue

                off_min = int(item.get("official_start_min", s_min))
                q_min = int(item.get("quota_min", max(0, e_min - off_min)))
                b_date = str(item.get("booking_date", today_str))
                status_val = str(item.get("status", "Waiting Check-In"))
                active_val = bool(item.get("is_active", True))
                src_val = str(item.get("source", "Student App"))
                res_id = str(item["res_id"])

                if active_val and status_val == "Checked-In":
                    if b_date > today_str or (b_date == today_str and s_min > now_min + 15):
                        status_val = "Waiting Check-In"
                        if src_val == "Librarian (Walk-In)":
                            src_val = "Librarian (Advance)"
                        changed = True

                res = Reservation(
                    res_id,
                    str(item["student_id"]),
                    str(item["student_name"]),
                    desk,
                    b_date,
                    s_min,
                    e_min,
                    official_start_min=off_min,
                    quota_min=q_min,
                    status=status_val,
                    is_active=active_val,
                    source=src_val,
                    created_at=item.get("created_at")
                )
                self.reservations.append(res)

                parts = res_id.split("-")
                if len(parts) == 2 and parts[1].isdigit():
                    num = int(parts[1])
                    if num > max_num:
                        max_num = num
            except Exception:
                continue

        self.next_id = max_num + 1
        if changed:
            self.save_data()

    def export_summary_report(self):
        self.auto_update_statuses()
        active_count = sum(1 for r in self.reservations if r.is_active)
        with open(self.report_file, "w", encoding="utf-8") as f:
            f.write("SMART LIBRARY DESK BOOKING SYSTEM - ADMIN REPORT\n")
            f.write("=" * 68 + "\n")
            f.write(f"Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("Operating Hours: 08:00 - 00:00 | Horizon: Up to 7 Days Ahead\n")
            f.write(f"Registered Students: {sum(1 for u in self.users if u.role == 'student')}\n")
            f.write(f"Total Records: {len(self.reservations)} | Active Bookings: {active_count}\n\n")
            f.write("DETAILED RESERVATION LOG:\n")
            f.write("-" * 68 + "\n")
            if not self.reservations:
                f.write("No reservations recorded.\n")
            for r in self.reservations:
                f.write(
                    f"{r.res_id} | Date: {r.booking_date} | Desk: {r.desk.desk_id} ({r.desk.zone}) | "
                    f"Time: {r.time_range_str()} ({r.duration_str()}) | "
                    f"Student: {r.student_name} ({r.student_id}) | "
                    f"Source: {r.source} | Status: {r.status}\n"
                )
        return self.report_file


class LibraryApp:
    def __init__(self, root: tk.Tk, system: LibrarySystem):
        self.root = root
        self.system = system
        self.current_user = None
        self.desk_buttons = {}
        self.date_label_to_iso = {}
        self.current_duration_map = {}
        self.pending_walkin = None
        self.walkin_banner = None
        self.lbl_walkin_banner = None
        self.grid_container = None
        self.auto_refresh_job = None

        self.root.title("Library Desk Reservation System - Group Yve (AII020)")
        self.root.geometry("1120x720")
        self.root.minsize(1020, 670)
        self.root.configure(bg="#f1f5f9")

        self.show_login_screen()

    def cancel_auto_refresh(self):
        if self.auto_refresh_job is not None:
            try:
                self.root.after_cancel(self.auto_refresh_job)
            except Exception:
                pass
            self.auto_refresh_job = None

    def clear_root(self):
        self.cancel_auto_refresh()
        for widget in self.root.winfo_children():
            widget.destroy()

    def auto_tick(self):
        if self.current_user is None:
            return
        changed = self.system.auto_update_statuses()
        if self.get_selected_date_iso() == self.system.get_today_str():
            self.sync_start_options_for_selected_date(initial=False)
        if changed or self.combo_start.get() == "Now":
            self.refresh_ui()
        self.auto_refresh_job = self.root.after(15000, self.auto_tick)

    def show_login_screen(self):
        self.clear_root()
        self.current_user = None
        self.pending_walkin = None
        self.system.auto_update_statuses()

        header = tk.Frame(self.root, bg="#1e293b", pady=16)
        header.pack(fill="x")
        tk.Label(
            header,
            text="LIBRARY DESK RESERVATION SYSTEM",
            fg="white",
            bg="#1e293b",
            font=("Segoe UI", 16, "bold")
        ).pack()
        tk.Label(
            header,
            text="Hours: 08:00 - 00:00 (Midnight)  |  Instant 'Now' Entry + 7-Day Advance Booking",
            fg="#cbd5e1",
            bg="#1e293b",
            font=("Segoe UI", 10)
        ).pack(pady=(2, 0))

        wrapper = tk.Frame(self.root, bg="#f1f5f9", padx=40, pady=32)
        wrapper.pack(fill="both", expand=True)
        wrapper.grid_columnconfigure(0, weight=1)
        wrapper.grid_columnconfigure(1, weight=1)

        login_card = tk.Frame(wrapper, bg="#ffffff", padx=28, pady=24, bd=1, relief="solid")
        login_card.grid(row=0, column=0, padx=16, pady=10, sticky="nsew")

        tk.Label(
            login_card,
            text="Sign In (Student / Librarian)",
            bg="#ffffff",
            fg="#0f172a",
            font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", pady=(0, 6))

        tk.Label(
            login_card,
            text="Enter your Student ID or Staff ID to access the system.",
            bg="#ffffff",
            fg="#64748b",
            font=("Segoe UI", 9)
        ).pack(anchor="w", pady=(0, 16))

        tk.Label(login_card, text="User ID (Student ID or Staff ID):", bg="#ffffff", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        entry_login_id = tk.Entry(login_card, font=("Segoe UI", 11), bd=1, relief="solid")
        entry_login_id.pack(fill="x", pady=(4, 12), ipady=4)

        tk.Label(login_card, text="Password:", bg="#ffffff", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        entry_login_pw = tk.Entry(login_card, font=("Segoe UI", 11), show="*", bd=1, relief="solid")
        entry_login_pw.pack(fill="x", pady=(4, 18), ipady=4)

        def do_login():
            uid = entry_login_id.get().strip()
            pw = entry_login_pw.get().strip()
            user = self.system.authenticate(uid, pw)
            if user is None:
                messagebox.showerror("Login Failed", "Invalid User ID or Password.")
                return
            self.current_user = user
            self.show_dashboard_screen()

        entry_login_pw.bind("<Return>", lambda e: do_login())

        tk.Button(
            login_card,
            text="Login to System",
            bg="#2563eb",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            pady=8,
            cursor="hand2",
            command=do_login
        ).pack(fill="x")

        hint_box = tk.Frame(login_card, bg="#eff6ff", padx=12, pady=10, bd=1, relief="solid")
        hint_box.pack(fill="x", pady=(20, 0))
        tk.Label(
            hint_box,
            text="Authorized Librarian Account (Pre-Defined):\nStaff ID: admin   |   Password: 1234",
            bg="#eff6ff",
            fg="#1e40af",
            justify="left",
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w")

        reg_card = tk.Frame(wrapper, bg="#ffffff", padx=28, pady=24, bd=1, relief="solid")
        reg_card.grid(row=0, column=1, padx=16, pady=10, sticky="nsew")

        tk.Label(
            reg_card,
            text="New Student Registration",
            bg="#ffffff",
            fg="#0f172a",
            font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", pady=(0, 6))

        tk.Label(
            reg_card,
            text="Create a personal student account to book desks instantly or up to 1 week ahead.",
            bg="#ffffff",
            fg="#64748b",
            font=("Segoe UI", 9)
        ).pack(anchor="w", pady=(0, 14))

        tk.Label(reg_card, text="Student ID:", bg="#ffffff", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        entry_reg_id = tk.Entry(reg_card, font=("Segoe UI", 10), bd=1, relief="solid")
        entry_reg_id.pack(fill="x", pady=(3, 10), ipady=3)

        tk.Label(reg_card, text="Full Name:", bg="#ffffff", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        entry_reg_name = tk.Entry(reg_card, font=("Segoe UI", 10), bd=1, relief="solid")
        entry_reg_name.pack(fill="x", pady=(3, 10), ipady=3)

        tk.Label(reg_card, text="Create Password:", bg="#ffffff", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        entry_reg_pw = tk.Entry(reg_card, font=("Segoe UI", 10), show="*", bd=1, relief="solid")
        entry_reg_pw.pack(fill="x", pady=(3, 16), ipady=3)

        def do_register():
            sid = entry_reg_id.get().strip()
            sname = entry_reg_name.get().strip()
            spw = entry_reg_pw.get().strip()
            ok, msg = self.system.register_student(sid, sname, spw)
            if ok:
                messagebox.showinfo("Registration Successful", msg)
                entry_login_id.delete(0, "end")
                entry_login_id.insert(0, sid)
                entry_reg_id.delete(0, "end")
                entry_reg_name.delete(0, "end")
                entry_reg_pw.delete(0, "end")
            else:
                messagebox.showwarning("Registration Warning", msg)

        tk.Button(
            reg_card,
            text="Create Student Account",
            bg="#16a34a",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            pady=8,
            cursor="hand2",
            command=do_register
        ).pack(fill="x")

        tk.Label(
            reg_card,
            text="* Rules: Open 08:00 - 00:00 | Single booking: 30m - 3h | Daily quota: 4h.\n"
                 "Unchecked reservations auto-release 15 minutes after start time.",
            bg="#ffffff",
            fg="#64748b",
            justify="left",
            font=("Segoe UI", 8, "italic")
        ).pack(anchor="w", pady=(14, 0))

    def show_dashboard_screen(self):
        self.clear_root()
        self.desk_buttons = {}
        self.pending_walkin = None
        is_admin = self.current_user.role == "librarian"

        date_pairs = self.system.get_bookable_dates()
        self.date_label_to_iso = {label: iso for label, iso in date_pairs}
        date_labels = [label for label, _ in date_pairs]

        header_bg = "#0f172a" if is_admin else "#1e3a8a"
        header = tk.Frame(self.root, bg=header_bg, pady=10, padx=16)
        header.pack(fill="x")

        role_badge = "LIBRARIAN / ADMIN PANEL" if is_admin else "STUDENT PORTAL"
        tk.Label(
            header,
            text=f"SMART LIBRARY (08:00 - 00:00)  |  {role_badge}",
            fg="white",
            bg=header_bg,
            font=("Segoe UI", 13, "bold")
        ).pack(side="left")

        tk.Button(
            header,
            text="Logout",
            bg="#ef4444",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=3,
            cursor="hand2",
            command=self.show_login_screen
        ).pack(side="right", padx=(10, 0))

        tk.Label(
            header,
            text=f"Logged in: {self.current_user.name} ({self.current_user.user_id})",
            fg="#e2e8f0",
            bg=header_bg,
            font=("Segoe UI", 10, "bold")
        ).pack(side="right", padx=8)

        control_frame = tk.Frame(self.root, bg="#ffffff", pady=10, padx=12, bd=1, relief="solid")
        control_frame.pack(fill="x", padx=16, pady=(10, 4))

        tk.Label(control_frame, text="Date:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.combo_date = ttk.Combobox(
            control_frame,
            values=date_labels,
            state="readonly",
            width=22,
            font=("Segoe UI", 9)
        )
        self.combo_date.current(0)
        self.combo_date.pack(side="left", padx=(0, 10))
        self.combo_date.bind("<<ComboboxSelected>>", lambda e: self.on_date_changed())

        tk.Label(control_frame, text="Start:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.combo_start = ttk.Combobox(
            control_frame,
            values=self.system.start_times,
            state="readonly",
            width=8,
            font=("Segoe UI", 9)
        )
        self.combo_start.pack(side="left", padx=(0, 10))
        self.combo_start.bind("<<ComboboxSelected>>", lambda e: self.on_start_time_changed())

        tk.Label(control_frame, text="Duration:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.combo_duration = ttk.Combobox(
            control_frame,
            values=list(self.system.durations.keys()),
            state="readonly",
            width=14,
            font=("Segoe UI", 9)
        )
        self.combo_duration.current(1)
        self.combo_duration.pack(side="left", padx=(0, 10))
        self.combo_duration.bind("<<ComboboxSelected>>", lambda e: self.refresh_ui())

        tk.Label(control_frame, text="Zone:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.combo_zone = ttk.Combobox(
            control_frame,
            values=self.system.zones,
            state="readonly",
            width=14,
            font=("Segoe UI", 9)
        )
        self.combo_zone.current(0)
        self.combo_zone.pack(side="left", padx=(0, 10))
        self.combo_zone.bind("<<ComboboxSelected>>", lambda e: self.refresh_ui())

        self.lbl_quota = None
        if is_admin:
            tk.Button(
                control_frame,
                text="Export Report",
                bg="#2563eb",
                fg="white",
                font=("Segoe UI", 9, "bold"),
                padx=10,
                pady=4,
                cursor="hand2",
                command=self.handle_export
            ).pack(side="right", padx=(4, 0))

            tk.Button(
                control_frame,
                text="+ Walk-In Assign (No Phone)",
                bg="#7c3aed",
                fg="white",
                font=("Segoe UI", 9, "bold"),
                padx=10,
                pady=4,
                cursor="hand2",
                command=self.open_walkin_student_dialog
            ).pack(side="right", padx=4)
        else:
            self.lbl_quota = tk.Label(
                control_frame,
                text="",
                bg="#dcfce7",
                fg="#166534",
                padx=10,
                pady=4,
                font=("Segoe UI", 9, "bold")
            )
            self.lbl_quota.pack(side="right")

        stats_frame = tk.Frame(self.root, bg="#e2e8f0", pady=6, padx=16)
        stats_frame.pack(fill="x", padx=16, pady=4)

        self.lbl_stats = tk.Label(
            stats_frame,
            text="",
            bg="#e2e8f0",
            fg="#0f172a",
            font=("Segoe UI", 9, "bold")
        )
        self.lbl_stats.pack(side="left")

        legend_text = (
            "Green: Available | Blue: Waiting Check-In (15m Auto-Release) | Red: Occupied"
            if is_admin else
            "Green: Available | Blue: Waiting Check-In (15m Auto-Release) | Red: Occupied (Click YOUR desk)"
        )
        tk.Label(
            stats_frame,
            text=legend_text,
            bg="#e2e8f0",
            fg="#334155",
            font=("Segoe UI", 8, "italic")
        ).pack(side="right")

        self.walkin_banner = tk.Frame(self.root, bg="#7c3aed", pady=6, padx=16)
        self.lbl_walkin_banner = tk.Label(
            self.walkin_banner,
            text="",
            bg="#7c3aed",
            fg="white",
            font=("Segoe UI", 9, "bold")
        )
        self.lbl_walkin_banner.pack(side="left")
        tk.Button(
            self.walkin_banner,
            text="Cancel Selection",
            bg="#ffffff",
            fg="#7c3aed",
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.cancel_walkin_mode
        ).pack(side="right")

        self.grid_container = tk.LabelFrame(
            self.root,
            text=" Library Floor Map (Live Auto-Refresh Every 15s) ",
            bg="#f1f5f9",
            fg="#1e293b",
            font=("Segoe UI", 10, "bold"),
            padx=10,
            pady=6
        )
        self.grid_container.pack(fill="both", expand=True, padx=16, pady=4)

        for col in range(4):
            self.grid_container.grid_columnconfigure(col, weight=1)
        for row in range(3):
            self.grid_container.grid_rowconfigure(row, weight=1)

        for index, desk in enumerate(self.system.desks):
            r = index // 4
            c = index % 4
            btn = tk.Button(
                self.grid_container,
                text="",
                font=("Segoe UI", 9, "bold"),
                fg="white",
                height=3,
                bd=0,
                cursor="hand2",
                command=lambda d_id=desk.desk_id: self.handle_desk_click(d_id)
            )
            btn.grid(row=r, column=c, padx=5, pady=5, sticky="nsew")
            self.desk_buttons[desk.desk_id] = btn

        table_title = " All System Reservations (7-Day Schedule) " if is_admin else " My Reservations (7-Day Schedule) "
        table_frame = tk.LabelFrame(
            self.root,
            text=table_title,
            bg="#f1f5f9",
            fg="#1e293b",
            font=("Segoe UI", 10, "bold"),
            padx=10,
            pady=5
        )
        table_frame.pack(fill="x", padx=16, pady=(4, 10))

        columns = ("res_id", "date", "desk", "zone", "time_window", "duration", "student", "source", "status")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=4)

        headings = {
            "res_id": ("Res ID", 68),
            "date": ("Date", 92),
            "desk": ("Desk", 52),
            "zone": ("Zone", 110),
            "time_window": ("Time Window", 105),
            "duration": ("Quota (+Bonus)", 100),
            "student": ("Student", 160),
            "source": ("Booked Via", 115),
            "status": ("Status", 140)
        }
        for col, (title, width) in headings.items():
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="center")

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="x", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.sync_start_options_for_selected_date(initial=True)
        self.refresh_ui()
        self.auto_refresh_job = self.root.after(15000, self.auto_tick)

    def update_walkin_banner(self):
        if self.pending_walkin is not None:
            sid, sname = self.pending_walkin
            self.lbl_walkin_banner.config(
                text=f"WALK-IN SEAT SELECTION: Click any GREEN (Available) desk below for {sname} ({sid})"
            )
            self.walkin_banner.pack(fill="x", padx=16, pady=(0, 4), before=self.grid_container)
        else:
            self.walkin_banner.pack_forget()

    def cancel_walkin_mode(self):
        self.pending_walkin = None
        self.update_walkin_banner()

    def get_selected_date_iso(self) -> str:
        return self.date_label_to_iso[self.combo_date.get()]

    def sync_start_options_for_selected_date(self, initial: bool = False):
        selected_date = self.get_selected_date_iso()
        options = self.system.get_start_options_for_date(selected_date)

        if not options:
            if len(self.combo_date["values"]) > 1:
                self.combo_date.current(1)
                selected_date = self.get_selected_date_iso()
                options = self.system.get_start_options_for_date(selected_date)

        prev_choice = self.combo_start.get()
        self.combo_start["values"] = options

        if initial or prev_choice not in options:
            self.combo_start.set(options[0])

        self.sync_allowed_durations()

    def on_date_changed(self):
        self.sync_start_options_for_selected_date(initial=False)
        self.refresh_ui()

    def on_start_time_changed(self):
        self.sync_allowed_durations()
        self.refresh_ui()

    def sync_allowed_durations(self):
        start_choice = self.combo_start.get()
        self.current_duration_map = self.system.get_allowed_durations_for_choice(start_choice)
        allowed_labels = list(self.current_duration_map.keys())
        current_label = self.combo_duration.get()

        self.combo_duration["values"] = allowed_labels
        if current_label not in allowed_labels:
            default_idx = 1 if "1 Hour" in allowed_labels else len(allowed_labels) - 1
            self.combo_duration.set(allowed_labels[default_idx])

    def get_selected_window(self):
        booking_date = self.get_selected_date_iso()
        start_choice = self.combo_start.get()
        dur_label = self.combo_duration.get()
        if dur_label not in self.current_duration_map:
            self.sync_allowed_durations()
            dur_label = self.combo_duration.get()
        dur_min = self.current_duration_map[dur_label]
        actual_start, official_start, end_min, quota_min, bonus_min = self.system.resolve_window(start_choice, dur_min)
        return booking_date, start_choice, dur_min, actual_start, official_start, end_min, quota_min, bonus_min

    def handle_desk_click(self, desk_id: str):
        self.system.auto_update_statuses()
        (
            booking_date,
            start_choice,
            dur_min,
            actual_start,
            official_start,
            end_min,
            quota_min,
            bonus_min
        ) = self.get_selected_window()
        is_admin = self.current_user.role == "librarian"

        existing_res = self.system.get_overlapping_reservation(desk_id, booking_date, actual_start, end_min)

        if is_admin and self.pending_walkin is not None:
            sid, sname = self.pending_walkin
            if existing_res is not None:
                messagebox.showwarning(
                    "Desk Not Available",
                    f"Desk {desk_id} is already booked during {existing_res.time_range_str()}.\n"
                    f"Please click any GREEN (Available) desk for {sname}."
                )
                return

            ok, msg = self.system.book_desk(sid, sname, desk_id, booking_date, start_choice, dur_min, source="Librarian")
            if ok:
                self.cancel_walkin_mode()
                messagebox.showinfo("Desk Assigned", msg)
                self.refresh_ui()
            else:
                messagebox.showwarning("Booking Rule Warning", msg)
                self.sync_start_options_for_selected_date()
                self.refresh_ui()
            return

        if existing_res is not None:
            if not is_admin and existing_res.student_id.lower() != self.current_user.user_id.lower():
                messagebox.showwarning(
                    "Desk Occupied",
                    f"Desk {desk_id} is booked on {booking_date} ({existing_res.time_range_str()}).\n"
                    f"Students can only manage their own reservations."
                )
                return
            self.open_manage_dialog(existing_res, is_admin)
            return

        if is_admin:
            self.open_walkin_specific_desk_dialog(desk_id)
        else:
            desk = self.system.get_desk_by_id(desk_id)
            bonus_line = (
                f"\nEarly Entry Bonus: +{bonus_min} min free until {min_to_time(official_start)}"
                if bonus_min > 0 else ""
            )
            confirm = messagebox.askyesno(
                "Confirm Desk Reservation",
                f"Book Desk {desk_id} ({desk.zone} - {desk.feature})?\n\n"
                f"Student: {self.current_user.name} ({self.current_user.user_id})\n"
                f"Date: {booking_date}\n"
                f"Time: {min_to_time(actual_start)} - {min_to_time(end_min)}\n"
                f"Quota Charged: {format_minutes_label(quota_min)}{bonus_line}"
            )
            if confirm:
                ok, msg = self.system.book_desk(
                    self.current_user.user_id,
                    self.current_user.name,
                    desk_id,
                    booking_date,
                    start_choice,
                    dur_min,
                    source="Student App"
                )
                if ok:
                    messagebox.showinfo("Booking Confirmed", msg)
                    self.refresh_ui()
                else:
                    messagebox.showwarning("Booking Rule Warning", msg)
                    self.sync_start_options_for_selected_date()
                    self.refresh_ui()

    def open_walkin_student_dialog(self):
        self.system.auto_update_statuses()
        (
            booking_date,
            start_choice,
            dur_min,
            actual_start,
            official_start,
            end_min,
            quota_min,
            bonus_min
        ) = self.get_selected_window()
        _, avail, _, _ = self.system.get_stats(booking_date, actual_start, end_min)
        if avail == 0:
            messagebox.showwarning(
                "No Empty Desks",
                f"All desks are booked on {booking_date} for {min_to_time(actual_start)} - {min_to_time(end_min)}."
            )
            return

        is_now = (
            booking_date == self.system.get_today_str()
            and (start_choice == "Now" or (actual_start <= self.system.get_now_minutes() < end_min))
        )
        bonus_txt = f" (+{bonus_min}m free until {min_to_time(official_start)})" if bonus_min > 0 else ""
        mode_note = (
            f"Immediate Entry{bonus_txt} -> Marked OCCUPIED directly."
            if is_now else
            "Future Time Slot -> Marked WAITING CHECK-IN (Blue)."
        )

        dialog = tk.Toplevel(self.root)
        dialog.title("Walk-In Student Registration")
        dialog.configure(bg="#ffffff")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        box = tk.Frame(dialog, bg="#ffffff", padx=22, pady=18)
        box.pack(fill="both", expand=True)

        tk.Label(
            box,
            text="Walk-In Student Details (No Phone)",
            bg="#ffffff",
            fg="#0f172a",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor="w")

        tk.Label(
            box,
            text=f"Date: {booking_date}  |  Time: {min_to_time(actual_start)} - {min_to_time(end_min)}  |  Quota: {format_minutes_label(quota_min)}",
            bg="#ffffff",
            fg="#475569",
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w", pady=(2, 2))

        tk.Label(
            box,
            text=mode_note,
            bg="#ffffff",
            fg="#dc2626" if is_now else "#2563eb",
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w", pady=(0, 10))

        tk.Label(box, text="Student ID:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        ent_id = tk.Entry(box, width=40, font=("Segoe UI", 10), bd=1, relief="solid")
        ent_id.pack(pady=(2, 10), ipady=3)
        ent_id.focus_set()

        tk.Label(box, text="Student Full Name:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        ent_name = tk.Entry(box, width=40, font=("Segoe UI", 10), bd=1, relief="solid")
        ent_name.pack(pady=(2, 16), ipady=3)

        def proceed_to_map():
            sid = ent_id.get().strip()
            sname = ent_name.get().strip()
            cur_date, cur_choice, cur_dur, *_ = self.get_selected_window()

            valid, msg = self.system.validate_student_slot(sid, sname, cur_date, cur_choice, cur_dur)
            if not valid:
                messagebox.showwarning("Validation Warning", msg)
                return

            self.pending_walkin = (sid, sname)
            dialog.destroy()
            self.update_walkin_banner()

        ent_name.bind("<Return>", lambda e: proceed_to_map())

        tk.Button(
            box,
            text="Continue -> Choose Desk on Map",
            bg="#7c3aed",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            width=38,
            pady=6,
            cursor="hand2",
            command=proceed_to_map
        ).pack(pady=3)

        tk.Button(
            box,
            text="Cancel",
            bg="#e2e8f0",
            fg="#1e293b",
            font=("Segoe UI", 9, "bold"),
            width=38,
            pady=5,
            cursor="hand2",
            command=dialog.destroy
        ).pack(pady=(4, 0))

    def open_walkin_specific_desk_dialog(self, desk_id: str):
        (
            booking_date,
            start_choice,
            dur_min,
            actual_start,
            official_start,
            end_min,
            quota_min,
            bonus_min
        ) = self.get_selected_window()
        desk = self.system.get_desk_by_id(desk_id)
        is_now = (
            booking_date == self.system.get_today_str()
            and (start_choice == "Now" or (actual_start <= self.system.get_now_minutes() < end_min))
        )
        bonus_txt = f" (+{bonus_min}m free until {min_to_time(official_start)})" if bonus_min > 0 else ""
        mode_note = (
            f"Status: Immediate Walk-In{bonus_txt} (Directly OCCUPIED)"
            if is_now else
            "Status: Future Time Slot (WAITING CHECK-IN)"
        )

        dialog = tk.Toplevel(self.root)
        dialog.title(f"Librarian Assignment - Desk {desk_id}")
        dialog.configure(bg="#ffffff")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        box = tk.Frame(dialog, bg="#ffffff", padx=22, pady=18)
        box.pack(fill="both", expand=True)

        tk.Label(
            box,
            text=f"Assign Desk {desk_id} ({desk.zone} - {desk.feature})",
            bg="#ffffff",
            fg="#0f172a",
            font=("Segoe UI", 11, "bold")
        ).pack(anchor="w")

        tk.Label(
            box,
            text=f"Date: {booking_date}  |  Time: {min_to_time(actual_start)} - {min_to_time(end_min)}  |  Quota: {format_minutes_label(quota_min)}",
            bg="#ffffff",
            fg="#475569",
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w", pady=(2, 2))

        tk.Label(
            box,
            text=mode_note,
            bg="#ffffff",
            fg="#dc2626" if is_now else "#2563eb",
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w", pady=(0, 10))

        tk.Label(box, text="Student ID:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        ent_id = tk.Entry(box, width=38, font=("Segoe UI", 10), bd=1, relief="solid")
        ent_id.pack(pady=(2, 10), ipady=3)
        ent_id.focus_set()

        tk.Label(box, text="Student Full Name:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        ent_name = tk.Entry(box, width=38, font=("Segoe UI", 10), bd=1, relief="solid")
        ent_name.pack(pady=(2, 14), ipady=3)

        def assign_now():
            sid = ent_id.get().strip()
            sname = ent_name.get().strip()
            ok, msg = self.system.book_desk(sid, sname, desk_id, booking_date, start_choice, dur_min, source="Librarian")
            if ok:
                dialog.destroy()
                messagebox.showinfo("Desk Assigned", msg)
                self.refresh_ui()
            else:
                messagebox.showwarning("Assignment Warning", msg)

        tk.Button(
            box,
            text="Confirm Desk Assignment",
            bg="#7c3aed",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            width=36,
            pady=6,
            cursor="hand2",
            command=assign_now
        ).pack(pady=3)

        tk.Button(
            box,
            text="Cancel",
            bg="#e2e8f0",
            fg="#1e293b",
            font=("Segoe UI", 9, "bold"),
            width=36,
            pady=5,
            cursor="hand2",
            command=dialog.destroy
        ).pack(pady=(4, 0))

    def open_manage_dialog(self, res: Reservation, is_admin: bool):
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Manage Desk {res.desk.desk_id}")
        dialog.configure(bg="#ffffff")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        box = tk.Frame(dialog, bg="#ffffff", padx=22, pady=18)
        box.pack(fill="both", expand=True)

        tk.Label(
            box,
            text=f"Desk {res.desk.desk_id} ({res.desk.zone} - {res.desk.feature})",
            bg="#ffffff",
            fg="#0f172a",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor="w")

        today_str = self.system.get_today_str()
        now_min = self.system.get_now_minutes()
        is_today = (res.booking_date == today_str)
        earliest_checkin = max(self.system.opening_min, res.start_min - 15)
        can_checkin_now = is_today and (earliest_checkin <= now_min < res.end_min)

        info_text = (
            f"Student: {res.student_name} ({res.student_id})\n"
            f"Date: {res.booking_date}\n"
            f"Time Window: {res.time_range_str()} ({res.duration_str()})\n"
            f"Booked Via: {res.source}\n"
            f"Status: {res.status}"
        )
        tk.Label(
            box,
            text=info_text,
            bg="#ffffff",
            fg="#334155",
            justify="left",
            font=("Segoe UI", 10),
            pady=10
        ).pack(anchor="w")

        def do_checkin():
            ok, msg = self.system.check_in_reservation(res.res_id)
            if ok:
                dialog.destroy()
                messagebox.showinfo("Checked-In", msg)
                self.refresh_ui()
            else:
                messagebox.showwarning("Check-In Schedule Rule", msg)
                self.refresh_ui()

        def do_cancel():
            ok, msg = self.system.cancel_before_checkin(res.res_id)
            dialog.destroy()
            if ok:
                messagebox.showinfo("Reservation Cancelled", msg)
                self.refresh_ui()

        def do_noshow_release():
            ok, msg = self.system.release_unattended_desk(res.res_id)
            dialog.destroy()
            if ok:
                messagebox.showinfo("Desk Released", msg)
                self.refresh_ui()

        if res.status == "Waiting Check-In":
            if can_checkin_now:
                tk.Button(
                    box,
                    text="Check-In (Confirm Arrival at Desk)",
                    bg="#2563eb",
                    fg="white",
                    font=("Segoe UI", 9, "bold"),
                    width=44,
                    pady=6,
                    cursor="hand2",
                    command=do_checkin
                ).pack(pady=4)
            else:
                if is_today and now_min < earliest_checkin:
                    wait_note = f"* Check-In opens today at {min_to_time(earliest_checkin)} (15 min before {min_to_time(res.start_min)})."
                    btn_lbl = f"Check-In (Opens Today at {min_to_time(earliest_checkin)})"
                else:
                    wait_note = f"* Check-In opens on {res.booking_date} at {min_to_time(earliest_checkin)}."
                    btn_lbl = f"Check-In (Opens on {res.booking_date})"

                tk.Label(
                    box,
                    text=wait_note,
                    bg="#ffffff",
                    fg="#2563eb",
                    font=("Segoe UI", 9, "italic")
                ).pack(anchor="w", pady=(0, 4))

                tk.Button(
                    box,
                    text=btn_lbl,
                    bg="#64748b",
                    fg="white",
                    font=("Segoe UI", 9, "bold"),
                    width=44,
                    pady=6,
                    cursor="hand2",
                    command=do_checkin
                ).pack(pady=4)

            tk.Button(
                box,
                text="Cancel Reservation & Free Desk",
                bg="#0d9488",
                fg="white",
                font=("Segoe UI", 9, "bold"),
                width=44,
                pady=6,
                cursor="hand2",
                command=do_cancel
            ).pack(pady=4)

        elif res.status == "Checked-In":
            leave_frame = tk.Frame(box, bg="#f8fafc", padx=10, pady=8, bd=1, relief="solid")
            leave_frame.pack(fill="x", pady=6)

            imm_min = now_min if (is_today and res.start_min < now_min < res.end_min) else res.start_min
            imm_lbl = (
                f"Leave Right Now ({min_to_time(imm_min)} - Free Desk Immediately)"
                if imm_min > res.start_min else
                "Leave Immediately (Free Entire Slot)"
            )
            step_options = [imm_lbl]
            step_map = {imm_lbl: imm_min}

            first_half = ((max(res.start_min, imm_min) // 30) + 1) * 30
            for m in range(first_half, res.end_min, 30):
                lbl = f"Leave at {min_to_time(m)} (Free {min_to_time(m)} - {min_to_time(res.end_min)})"
                step_options.append(lbl)
                step_map[lbl] = m

            tk.Label(
                leave_frame,
                text="Early Check-Out Point:",
                bg="#f8fafc",
                fg="#0f172a",
                font=("Segoe UI", 9, "bold")
            ).pack(anchor="w")

            combo_leave = ttk.Combobox(leave_frame, values=step_options, state="readonly", width=41, font=("Segoe UI", 9))
            combo_leave.current(0)
            combo_leave.pack(pady=(4, 6))

            def do_early_checkout():
                chosen_min = step_map[combo_leave.get()]
                ok, msg = self.system.early_check_out(res.res_id, chosen_min)
                dialog.destroy()
                if ok:
                    messagebox.showinfo("Early Check-Out", msg)
                    self.refresh_ui()

            tk.Button(
                leave_frame,
                text="Confirm Early Check-Out & Free Remaining Time",
                bg="#0d9488",
                fg="white",
                font=("Segoe UI", 9, "bold"),
                width=41,
                pady=6,
                cursor="hand2",
                command=do_early_checkout
            ).pack()

        if is_admin and is_today and (now_min >= res.start_min or res.status == "Checked-In"):
            tk.Button(
                box,
                text="Admin: No-Show / Unattended Desk Release",
                bg="#dc2626",
                fg="white",
                font=("Segoe UI", 9, "bold"),
                width=44,
                pady=6,
                cursor="hand2",
                command=do_noshow_release
            ).pack(pady=4)

        tk.Button(
            box,
            text="Close",
            bg="#e2e8f0",
            fg="#1e293b",
            font=("Segoe UI", 9, "bold"),
            width=44,
            pady=5,
            cursor="hand2",
            command=dialog.destroy
        ).pack(pady=(8, 0))

    def handle_export(self):
        path = self.system.export_summary_report()
        messagebox.showinfo("Report Exported", f"Admin summary report saved:\n{path}")
        self.refresh_ui()

    def refresh_ui(self):
        self.system.auto_update_statuses()
        (
            booking_date,
            start_choice,
            dur_min,
            actual_start,
            official_start,
            end_min,
            quota_min,
            bonus_min
        ) = self.get_selected_window()
        selected_zone = self.combo_zone.get()
        is_admin = self.current_user.role == "librarian"

        total, avail, booked, rate = self.system.get_stats(booking_date, actual_start, end_min)
        window_label = f"{min_to_time(actual_start)} - {min_to_time(end_min)}"
        bonus_info = f" (+{bonus_min}m Bonus -> Starts {min_to_time(official_start)})" if bonus_min > 0 else ""

        self.lbl_stats.config(
            text=f"Date: {booking_date}  |  Window: {window_label}{bonus_info}  |  "
                 f"Available: {avail}/{total}  |  Occupancy: {rate}%"
        )

        if not is_admin and self.lbl_quota is not None:
            used_min = self.system.get_student_daily_used_minutes(self.current_user.user_id, booking_date)
            used_hrs = used_min / 60
            max_hrs = self.system.max_daily_min / 60
            self.lbl_quota.config(text=f"Daily Quota ({booking_date}): {used_hrs:g} / {max_hrs:g} Hrs")

        for desk in self.system.desks:
            btn = self.desk_buttons[desk.desk_id]
            res = self.system.get_overlapping_reservation(desk.desk_id, booking_date, actual_start, end_min)
            in_filter = (selected_zone == "All Zones" or desk.zone == selected_zone)

            if res is None:
                if in_filter:
                    btn.config(
                        bg="#16a34a",
                        activebackground="#15803d",
                        text=f"[{desk.desk_id}] {desk.zone}\n({desk.feature})\nAVAILABLE"
                    )
                else:
                    btn.config(
                        bg="#94a3b8",
                        activebackground="#64748b",
                        text=f"[{desk.desk_id}] {desk.zone}\n({desk.feature})\nAvailable (Filtered)"
                    )
            else:
                is_waiting = (res.status == "Waiting Check-In")
                is_mine = (not is_admin and res.student_id.lower() == self.current_user.user_id.lower())

                if is_admin:
                    short_name = res.student_name[:14]
                    if is_waiting:
                        btn.config(
                            bg="#2563eb",
                            activebackground="#1d4ed8",
                            text=f"[{desk.desk_id}] WAITING CHECK-IN\n{res.time_range_str()}\n{short_name} ({res.student_id})"
                        )
                    else:
                        btn.config(
                            bg="#dc2626",
                            activebackground="#b91c1c",
                            text=f"[{desk.desk_id}] OCCUPIED\n{res.time_range_str()}\n{short_name} ({res.student_id})"
                        )
                elif is_mine:
                    if is_waiting:
                        btn.config(
                            bg="#2563eb",
                            activebackground="#1d4ed8",
                            text=f"[{desk.desk_id}] YOUR DESK (CHECK-IN)\n{res.time_range_str()}\nClick to Manage"
                        )
                    else:
                        btn.config(
                            bg="#dc2626",
                            activebackground="#b91c1c",
                            text=f"[{desk.desk_id}] YOUR DESK (ACTIVE)\n{res.time_range_str()}\nClick for Early Leave"
                        )
                else:
                    if is_waiting:
                        btn.config(
                            bg="#2563eb",
                            activebackground="#1d4ed8",
                            text=f"[{desk.desk_id}] {desk.zone}\nWAITING CHECK-IN\n{res.time_range_str()}"
                        )
                    else:
                        btn.config(
                            bg="#991b1b",
                            activebackground="#7f1d1d",
                            text=f"[{desk.desk_id}] {desk.zone}\nOCCUPIED\n{res.time_range_str()}"
                        )

        for row in self.tree.get_children():
            self.tree.delete(row)

        for r in reversed(self.system.reservations):
            if not is_admin and r.student_id.lower() != self.current_user.user_id.lower():
                continue
            self.tree.insert("", "end", values=(
                r.res_id,
                r.booking_date,
                r.desk.desk_id,
                r.desk.zone,
                r.time_range_str(),
                r.duration_str(),
                f"{r.student_name} ({r.student_id})",
                r.source,
                r.status
            ))


if __name__ == "__main__":
    root = tk.Tk()
    library_system = LibrarySystem()
    app = LibraryApp(root, library_system)
    root.mainloop()