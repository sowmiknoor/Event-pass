// Icons exported from the Figma design (src/assets/icons). Each SVG keeps its
// own width/height; render with <img> at the size noted.
import bell from "../assets/icons/bell.svg";
import calendar from "../assets/icons/calendar.svg";
import checkGreen from "../assets/icons/check-green.svg";
import checkGreenSm from "../assets/icons/check-green-sm.svg";
import checkIndigo from "../assets/icons/check-indigo.svg";
import chevron from "../assets/icons/chevron.svg";
import clock from "../assets/icons/clock.svg";
import clockLg from "../assets/icons/clock-lg.svg";
import close from "../assets/icons/close.svg";
import flame from "../assets/icons/flame.svg";
import info from "../assets/icons/info.svg";
import mic from "../assets/icons/mic.svg";
import pencil from "../assets/icons/pencil.svg";
import pin from "../assets/icons/pin.svg";
import pinLg from "../assets/icons/pin-lg.svg";
import plus from "../assets/icons/plus.svg";
import search from "../assets/icons/search.svg";
import star from "../assets/icons/star.svg";
import users from "../assets/icons/users.svg";
import usersLg from "../assets/icons/users-lg.svg";

export const icons = {
  bell, // 20
  calendar, // 16
  checkGreen, // 16
  checkGreenSm, // 12
  checkIndigo, // 14
  chevron, // 14
  clock, // 14
  clockLg, // 15
  close, // 18
  flame, // 16
  info, // 14
  mic, // 15
  pencil, // 16
  pin, // 14
  pinLg, // 15
  plus, // 14
  search, // 16
  star, // 16
  users, // 14
  usersLg, // 15
};

export function Icon({ src, size, className = "" }) {
  return <img src={src} alt="" width={size} height={size} className={`shrink-0 ${className}`} />;
}
