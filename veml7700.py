#!/usr/bin/env python3.12
# -*- coding: utf-8 -*-

# Very useful resources:
# https://www.vishay.com/docs/84286/veml7700.pdf
# https://www.vishay.com/docs/84323/designingveml7700.pdf

import sys
import time
import smbus2
from ctypes import c_uint16, LittleEndianStructure, BigEndianStructure, Union


class ConfigurationRegisterBits(LittleEndianStructure if sys.byteorder == "little" else BigEndianStructure):
    _fields_ = [
        ("shut_down", c_uint16, 1),
        ("interrupt_enable", c_uint16, 1),
        ("reserved1", c_uint16, 2),
        ("persistence_protect_number", c_uint16, 2),
        ("integration_time", c_uint16, 4),
        ("reserved2", c_uint16, 1),
        ("gain", c_uint16, 2),
        ("reserved3", c_uint16, 3)
    ]


class ConfigurationRegister(Union):
    REGISTER_ADDRESS = 0

    POWER_ON = 0
    SHUT_DOWN = 1

    INTEGRATION_TIME_25_MS = 0b1100
    INTEGRATION_TIME_50_MS = 0b1000
    INTEGRATION_TIME_100_MS = 0b0000
    INTEGRATION_TIME_200_MS = 0b0001
    INTEGRATION_TIME_400_MS = 0b0010
    INTEGRATION_TIME_800_MS = 0b0011

    integration_times = {
        INTEGRATION_TIME_25_MS : 25.0,
        INTEGRATION_TIME_50_MS : 50.0,
        INTEGRATION_TIME_100_MS : 100.0,
        INTEGRATION_TIME_200_MS : 200.0,
        INTEGRATION_TIME_400_MS : 400.0,
        INTEGRATION_TIME_800_MS : 800.0
    }

    GAIN_1_8 = 0b10
    GAIN_1_4 = 0b11
    GAIN_1 = 0b00
    GAIN_2 = 0b01

    gains = {
        GAIN_1_8 : 1.0 / 8.0,
        GAIN_1_4 : 1.0 / 4.0,
        GAIN_1 : 1.0,
        GAIN_2 : 2.0
    }

    RESOLUTION_800MS_GAIN2 = 0.0042

    _fields_ = [("b", ConfigurationRegisterBits), ("asint", c_uint16)]

    def __init__(self, i2c_bus, device_address):
        self._i2c_bus = i2c_bus
        self._device_address = device_address
        self.asint = 0

    def commit(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self.b, key, value)

        self._i2c_bus.write_i2c_block_data(self._device_address, self.REGISTER_ADDRESS, self.asint.to_bytes(2, "little"))

    def resolution(self):
        return self.RESOLUTION_800MS_GAIN2 * self.gains[self.GAIN_2] * self.integration_times[self.INTEGRATION_TIME_800_MS] / (self.gains[self.b.gain] * self.integration_times[self.b.integration_time])

    def integration_time(self):
        return self.integration_times[self.b.integration_time]


class VEML7700:
    HIGHT_THRESHOLD_WINDOW_REGISTER_ADDRESS = 1
    LOW_THRESHOLD_WINDOW_REGISTER_ADDRESS = 2
    POWER_SAVING_REGISTER_ADDRESS = 3
    AMBIENT_LIGHT_REGISTER_ADDRESS = 4

    DEFAULT_VEML7700_I2C_BUS = 1
    DEFAULT_VEML7700_I2C_ADDRESS = 0x10

    def __init__(self, i2c_bus_number = DEFAULT_VEML7700_I2C_BUS, device_address = DEFAULT_VEML7700_I2C_ADDRESS):
        self._device_address = device_address
        self._i2c_bus = smbus2.SMBus(i2c_bus_number)
        self._configuration_register = ConfigurationRegister(self._i2c_bus, self._device_address)

        self._i2c_bus.write_word_data(self._device_address, self.HIGHT_THRESHOLD_WINDOW_REGISTER_ADDRESS, 0)
        self._i2c_bus.write_word_data(self._device_address, self.LOW_THRESHOLD_WINDOW_REGISTER_ADDRESS, 0)
        self._i2c_bus.write_word_data(self._device_address, self.POWER_SAVING_REGISTER_ADDRESS, 0)

    def read_counts(self):
        time.sleep(self._configuration_register.integration_time() * 1.5 / 1000.0)
        return self._i2c_bus.read_word_data(self._device_address, self.AMBIENT_LIGHT_REGISTER_ADDRESS)

    def increase_gain_adjusting(self):
        gain_list = (ConfigurationRegister.GAIN_1_4, ConfigurationRegister.GAIN_1, ConfigurationRegister.GAIN_2)
        for gain_value in gain_list:
            self._configuration_register.commit(shut_down = ConfigurationRegister.SHUT_DOWN, gain = gain_value)
            self._configuration_register.commit(shut_down = ConfigurationRegister.POWER_ON)

            counts = self.read_counts()
            # print("Counts(g=", gain_index + 1, ", it=2):", counts, "lux=", self.correct_non_linear_distortion(counts * self._configuration_register.resolution()))

            if counts > 100:
                break

        return counts

    def increase_integration_time_adjusting(self):
        integration_time_list = (ConfigurationRegister.INTEGRATION_TIME_200_MS, ConfigurationRegister.INTEGRATION_TIME_400_MS, ConfigurationRegister.INTEGRATION_TIME_800_MS)
        for integration_time_value in integration_time_list:
            self._configuration_register.commit(shut_down = ConfigurationRegister.SHUT_DOWN, integration_time = integration_time_value)
            self._configuration_register.commit(shut_down = ConfigurationRegister.POWER_ON)

            counts = self.read_counts()
            # print("Counts(g=3, it=", integration_time_index + 3, "):", counts, "lux=", self.correct_non_linear_distortion(counts * self._configuration_register.resolution()))

            if counts > 100:
                break

        return counts

    def decrease_integration_time_adjusting(self):
        integration_time_list = (ConfigurationRegister.INTEGRATION_TIME_50_MS, ConfigurationRegister.INTEGRATION_TIME_25_MS)
        for integration_time_value in integration_time_list:
            self._configuration_register.commit(shut_down = ConfigurationRegister.SHUT_DOWN, integration_time = integration_time_value)
            self._configuration_register.commit(shut_down = ConfigurationRegister.POWER_ON)

            counts = self.read_counts()
            # print("Counts(g=0, it=", 1 - integration_time_index, "):", counts, "lux=", self.correct_non_linear_distortion(counts * self._configuration_register.resolution()))

            if counts <= 10000:
                break

        return counts

    def correct_non_linear_distortion(self, lux):
        if lux <= 1000:
            return lux

        # print("raw lux =", lux)
        return 6.0135e-13 * (lux ** 4) - 9.3924e-9 * (lux ** 3) + 8.1488e-5 * (lux ** 2) + 1.0023 * lux

    def read_lux(self):
        self._configuration_register.commit(shut_down = ConfigurationRegister.SHUT_DOWN, integration_time = ConfigurationRegister.INTEGRATION_TIME_100_MS, gain = ConfigurationRegister.GAIN_1_8)
        self._configuration_register.commit(shut_down = ConfigurationRegister.POWER_ON)

        counts = self.read_counts()
        # print("Counts(g=0, it=2):", counts, "lux=", self.correct_non_linear_distortion(counts * self._configuration_register.resolution()))

        if counts <= 100:
            counts = self.increase_gain_adjusting()
            if counts <= 100:
                counts = self.increase_integration_time_adjusting()
        elif counts > 10000:
            counts = self.decrease_integration_time_adjusting()

        self._configuration_register.commit(shut_down = ConfigurationRegister.SHUT_DOWN)

        return self.correct_non_linear_distortion(counts * self._configuration_register.resolution())

    def close(self):
        self._configuration_register.commit(shut_down = ConfigurationRegister.SHUT_DOWN)
        self._i2c_bus.close()


if __name__ == "__main__":
    veml7700 = VEML7700()

    try:
        while True:
            print("Light:", veml7700.read_lux(), "lx")
    finally:
        veml7700.close()
