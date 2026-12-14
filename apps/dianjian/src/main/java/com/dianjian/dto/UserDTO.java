package com.dianjian.dto;

import lombok.Data;

@Data
public class UserDTO {
    private Long id;
    private String nickName;
    private String icon;

    /** 平台角色：user / agent / admin */
    private String role;
}
