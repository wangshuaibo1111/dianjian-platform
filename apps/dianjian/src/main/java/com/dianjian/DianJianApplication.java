package com.dianjian;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

@MapperScan({"com.dianjian.mapper", "com.dianjian.agent.mapper"})
@SpringBootApplication
@EnableScheduling
public class DianJianApplication {

    public static void main(String[] args) {
        SpringApplication.run(DianJianApplication.class, args);
    }

}
